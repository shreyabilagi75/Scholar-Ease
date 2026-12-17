# ScholarEase (Python edition)

This is the Python + SQLite conversion of the supplied ScholarEase PHP/MySQL project.

## Requirements
- Python 3.9 or newer
- No pip packages required
- No XAMPP, PHP, Apache, or MySQL required

## Run in VS Code (Windows)
1. Extract this folder.
2. Open the `ScholarEase-Python` folder in VS Code.
3. Open Terminal → New Terminal.
4. Run:

   ```bash
   python app.py
   ```

   If `python` is not recognized, try `py app.py`.

5. Open http://localhost:8000 in your browser.
6. Press `Ctrl+C` in the terminal to stop the server.

The SQLite database file (`scholarease.db`) is created automatically on first run and is seeded with the three sample scholarships.

## Features
- Student registration and login
- Scholarship listing and search
- Sample eligibility comparison using annual family income and academic percentage
- Application submission
- Optional PDF/JPG/PNG document upload (2 MB maximum)
- Student dashboard with application status
- Admin page to update application status

## Admin access for local demo
Register a normal student account first. Then open the terminal in this folder and run:

```bash
python
```

At the Python prompt, paste:

```python
import sqlite3
db = sqlite3.connect("scholarease.db")
db.execute("UPDATE users SET role='admin' WHERE email=?", ("your-email@example.com",))
db.commit()
db.close()
exit()
```

Replace the email with the one you registered. Log out and log in again. The Admin link will appear.

## Notes
- Scholarship records and criteria are fictional sample data, not live government scholarships.
- Eligibility is a comparison against the sample criteria only. It does not guarantee an award.
- This is intended for local academic demonstration, not public deployment. Add production-grade session management, security review, HTTPS, rate limiting, secure upload isolation, and backups before deployment.
- Uploaded documents are stored in `storage/uploads`. Do not upload real sensitive student documents for a classroom demo.
