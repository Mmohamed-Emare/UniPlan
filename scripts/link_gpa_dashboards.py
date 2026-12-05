from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


# ============================================================
# STUDENT DASHBOARD
# ============================================================

student_path = ROOT / "app/templates/dashboard.html"

student_source = student_path.read_text(encoding="utf-8")

student_old = '''                <span class="module-status">Workspace module</span>
            </article>

            <article class="workspace-card">
                <div class="card-number">04</div>'''

student_new = '''                <span class="module-status">Workspace module</span>

                <a
                    href="{{ url_for('gpa.calculator') }}"
                    class="workspace-module-link"
                >
                    Open GPA Calculator →
                </a>

            </article>

            <article class="workspace-card">
                <div class="card-number">04</div>'''

if student_old not in student_source:
    raise SystemExit(
        "Student GPA card insertion point was not found. "
        "No dashboard files were changed."
    )


# ============================================================
# ADMIN DASHBOARD
# ============================================================

admin_path = ROOT / "app/templates/admin/dashboard.html"

admin_source = admin_path.read_text(encoding="utf-8")

admin_old = '''        </div>
    </section>


    <section class="admin-semester">'''

admin_new = '''            <a
                href="{{ url_for('admin.gpa_scale') }}"
                class="admin-tool-card"
            >
                <div class="admin-tool-info">
                    <div class="admin-tool-icon" aria-hidden="true">◈</div>

                    <div class="admin-tool-text">
                        <h3>GPA Scale Management</h3>

                        <p>
                            Configure the simulated letter-grade ranges
                            and their corresponding GPA points.
                        </p>
                    </div>
                </div>

                <span class="admin-tool-arrow" aria-hidden="true">→</span>
            </a>

        </div>
    </section>


    <section class="admin-semester">'''

if admin_old not in admin_source:
    raise SystemExit(
        "Admin tools insertion point was not found. "
        "No dashboard files were changed."
    )


# ============================================================
# WRITE ONLY AFTER ALL CHECKS PASS
# ============================================================

student_source = student_source.replace(
    student_old,
    student_new,
    1
)

admin_source = admin_source.replace(
    admin_old,
    admin_new,
    1
)

student_path.write_text(
    student_source,
    encoding="utf-8"
)

admin_path.write_text(
    admin_source,
    encoding="utf-8"
)

print("PASS: Student Dashboard GPA link added.")
print("PASS: Admin Dashboard GPA Scale link added.")