NAAR COMPLETE FLASK WEBSITE

Run on Windows:
1. Extract this folder and open it in VS Code.
2. Open Terminal.
3. Run:
   py -m venv venv
   venv\Scripts\activate
   pip install -r requirements.txt
   py app.py
4. Open http://127.0.0.1:5000

Admin:
http://127.0.0.1:5000/admin/login
Default local testing login:
Username: admin
Password: change-this-password

Before deploying, set NAAR_ADMIN_USER, NAAR_ADMIN_PASSWORD and
NAAR_SECRET_KEY environment variables to strong unique values.

The initial entries are example preparedness topics, not live incident reports.
SQLite database is created automatically in instance/naar.db.


GOOGLE USER SIGN-IN SETUP
1. Create a Google OAuth 2.0 Client ID in Google Cloud Console. Choose Web application.
2. Add your local redirect URI: http://127.0.0.1:5000/login/google/callback
3. Set these environment variables in the terminal before starting Flask:
   $env:GOOGLE_CLIENT_ID="your-client-id"
   $env:GOOGLE_CLIENT_SECRET="your-client-secret"
   $env:NAAR_SECRET_KEY="a-long-random-secret"
4. Install updated requirements: pip install -r requirements.txt
5. Run: py app.py
6. Open http://127.0.0.1:5000/login and choose Continue with Google.

For production, add the HTTPS callback URL in Google Cloud Console, use HTTPS, set
NAAR_HTTPS_ONLY=1, and store secrets securely. Never commit OAuth credentials to GitHub.
Google sign-in creates a normal user account in the SQLite users table. It does not
grant administrator access; the existing admin login remains separate.
