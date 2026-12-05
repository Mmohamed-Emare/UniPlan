
def validate_registration_data(data):
    full_name = data.get("full_name", "").strip()
    email = data.get("email", "").strip().lower()
    password = data.get("password", "")
    student_number = data.get("student_number", "").strip()
    program = data.get("program", "").strip()
    academic_level = data.get("academic_level", "")

    if not all([full_name, email, password,
                student_number, program, academic_level]):
        return "All fields are required."

    if "@" not in email or "." not in email:
        return "Please enter a valid email address."

    if len(password) < 8:
        return "Password must be at least 8 characters."

    if not academic_level.isdigit() or int(academic_level) < 1:
        return "Academic level must be a positive number."

    return None
