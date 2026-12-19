import json
import re
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path
from uuid import uuid4

from pypdf import PdfReader


class AIStudyLabError(ValueError):
    """A safe, user-displayable AI Study Lab validation or provider error."""


class AIStudyLabService:
    ALLOWED_EXTENSIONS = {".pdf", ".txt"}
    MAX_UPLOAD_BYTES = 10 * 1024 * 1024
    MAX_EXTRACTED_CHARS = 24000
    MAX_QUESTIONS = 8
    OLLAMA_URL = "http://127.0.0.1:11434/api/generate"
    MODEL_NAME = "qwen3.5:4b"

    def __init__(self, repository, storage_directory: str | Path):
        self.repository = repository
        self.storage_directory = Path(storage_directory)

    @staticmethod
    def _now():
        return datetime.now().replace(microsecond=0).isoformat()

    def list_uploads(self, db, student_id):
        return self.repository.list_uploads(db, student_id)

    def get_owned_upload(self, db, upload_id, student_id):
        return self.repository.get_owned_upload(db, upload_id, student_id)

    def upload_material(self, db, student_id, uploaded_file, title):
        if uploaded_file is None or not uploaded_file.filename:
            raise AIStudyLabError("Choose a PDF or TXT file to upload.")

        original_name = Path(uploaded_file.filename).name
        extension = Path(original_name).suffix.lower()
        if extension not in self.ALLOWED_EXTENSIONS:
            raise AIStudyLabError("Only PDF and TXT files are supported.")

        data = uploaded_file.read(self.MAX_UPLOAD_BYTES + 1)
        if not data:
            raise AIStudyLabError("The selected file is empty.")
        if len(data) > self.MAX_UPLOAD_BYTES:
            raise AIStudyLabError("The file must not exceed 10 MB.")

        if extension == ".pdf":
            try:
                from io import BytesIO
                reader = PdfReader(BytesIO(data), strict=True)
                if reader.is_encrypted:
                    raise AIStudyLabError("Password-protected PDFs are not supported.")
                extracted = "\\n".join(
                    page.extract_text() or "" for page in reader.pages
                )
            except AIStudyLabError:
                raise
            except Exception as exc:
                raise AIStudyLabError("The PDF could not be read. Check that it is a valid PDF.") from exc
        else:
            try:
                extracted = data.decode("utf-8-sig")
            except UnicodeDecodeError as exc:
                raise AIStudyLabError("TXT files must use UTF-8 text encoding.") from exc

        extracted = re.sub(r"\\x00", "", extracted).strip()
        if len(extracted) < 80:
            raise AIStudyLabError(
                "Not enough readable text was found. Try a text-based PDF or a longer TXT file."
            )
        extracted = extracted[: self.MAX_EXTRACTED_CHARS]

        safe_title = (title or "").strip()[:150] or Path(original_name).stem[:150]
        self.storage_directory.mkdir(parents=True, exist_ok=True)
        stored_path = self.storage_directory / f"{uuid4().hex}{extension}"
        stored_path.write_bytes(data)

        try:
            upload_id = self.repository.insert_upload(
                db,
                student_id=student_id,
                title=safe_title,
                original_file_name=original_name,
                stored_file_path=str(stored_path),
                file_type=extension[1:].upper(),
                extracted_text=extracted,
                uploaded_at=self._now(),
            )
        except Exception:
            stored_path.unlink(missing_ok=True)
            raise

        return upload_id

    def _call_ollama(self, extracted_text):
        prompt = (
            "You are UniPlan AI Study Lab, an educational quiz generator. "
            "Use only the supplied study material. Create exactly 5 useful "
            "multiple-choice questions with four options each. Avoid ambiguity. "
            "Return ONLY valid JSON with this schema: "
            '{"questions":[{"question":"...","options":[{"label":"A","text":"...","is_correct":false},'
            '{"label":"B","text":"...","is_correct":true},{"label":"C","text":"...","is_correct":false},'
            '{"label":"D","text":"...","is_correct":false}],'
            '"reference_answer":"B","explanation":"..."}]}. '
            "Every question must have exactly one correct option. "
            "Do not include markdown fences.\n\nSTUDY MATERIAL:\n"
            + extracted_text
        )
        body = json.dumps({
            "model": self.MODEL_NAME,
            "prompt": prompt,
            "stream": False,
            "format": "json",
            "options": {"temperature": 0.2, "top_p": 0.85, "num_predict": 3500},
        }).encode("utf-8")
        request = urllib.request.Request(
            self.OLLAMA_URL,
            data=body,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=180) as response:
                payload = json.loads(response.read().decode("utf-8"))
            raw = payload.get("response", "")
            result = json.loads(raw)
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, KeyError) as exc:
            raise AIStudyLabError(
                "The local AI model is unavailable or returned an invalid response. Make sure Ollama is running."
            ) from exc

        questions = result.get("questions") if isinstance(result, dict) else None
        if not isinstance(questions, list) or not 3 <= len(questions) <= self.MAX_QUESTIONS:
            raise AIStudyLabError("The AI could not create a valid quiz from this material. Try another file.")

        cleaned = []
        for item in questions:
            if not isinstance(item, dict):
                continue
            question = str(item.get("question", "")).strip()[:1000]
            options = item.get("options")
            explanation = str(item.get("explanation", "")).strip()[:2000]
            if not question or not isinstance(options, list) or len(options) != 4:
                continue
            normalized = []
            correct_count = 0
            for index, option in enumerate(options):
                if not isinstance(option, dict):
                    continue
                text = str(option.get("text", "")).strip()[:500]
                label = chr(65 + index)
                is_correct = option.get("is_correct") is True
                if not text:
                    break
                correct_count += int(is_correct)
                normalized.append({
                    "label": label,
                    "text": text,
                    "is_correct": is_correct,
                })
            if len(normalized) != 4 or correct_count != 1:
                continue
            correct = next(option["label"] for option in normalized if option["is_correct"])
            cleaned.append({
                "type": "MCQ",
                "question": question,
                "options": normalized,
                "reference_answer": correct,
                "explanation": explanation or "Review the related section in your uploaded material.",
            })

        if len(cleaned) < 3:
            raise AIStudyLabError("The AI response did not contain enough valid questions. Please generate again.")
        return cleaned[: self.MAX_QUESTIONS]

    def generate_quiz(self, db, upload_id, student_id):
        upload = self.repository.get_owned_upload(db, upload_id, student_id)
        if upload is None:
            return None, "Study material not found."
        questions = self._call_ollama(upload["extracted_text"])
        output_text = json.dumps(
            {"question_count": len(questions), "source_title": upload["title"]},
            ensure_ascii=False,
        )
        quiz_id = self.repository.create_quiz(
            db,
            upload_id=upload_id,
            content_text=output_text,
            provider_tag=f"ollama:{self.MODEL_NAME}",
            questions=questions,
            created_at=self._now(),
        )
        return quiz_id, None

    def get_quiz(self, db, quiz_id, student_id):
        return self.repository.get_owned_quiz(db, quiz_id, student_id)

    def get_latest_quiz(self, db, upload_id, student_id):
        return self.repository.get_latest_quiz_for_upload(db, upload_id, student_id)

    def submit_quiz(self, db, quiz_id, student_id, form_data):
        quiz = self.repository.get_owned_quiz(db, quiz_id, student_id)
        if quiz is None:
            return None, "Quiz not found."

        answers = []
        correct_total = 0
        for question in quiz["questions"]:
            options = question["options"]
            correct_option = next((o for o in options if o["is_correct"]), None)
            selected_id = form_data.get(f"question_{question['question_id']}", type=int)
            selected = next((o for o in options if o["option_id"] == selected_id), None)
            is_correct = bool(selected and selected["is_correct"])
            correct_total += int(is_correct)
            answers.append({
                "question_id": question["question_id"],
                "selected_option_id": selected["option_id"] if selected else None,
                "short_answer_text": None,
                "is_correct": is_correct,
            })

        if not answers:
            return None, "This quiz has no questions."
        score = round(correct_total * 100 / len(answers), 2)
        attempt_id = self.repository.create_attempt(
            db,
            student_id=student_id,
            ai_output_id=quiz_id,
            submitted_at=self._now(),
            score_percent=score,
            answers=answers,
        )
        return attempt_id, None

    def get_attempt(self, db, attempt_id, student_id):
        return self.repository.get_owned_attempt(db, attempt_id, student_id)

    def list_attempts(self, db, quiz_id, student_id):
        return self.repository.list_attempts(db, quiz_id, student_id)
