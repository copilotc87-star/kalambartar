# LMS Application for Render & Mobile Deployment

This repository contains a full Learning Management System (LMS) built with Flask and SQLite.

## Default Credentials
- Username: `admin`
- Password: `0147`

## Features Included
1. Admin Dashboard & User Creation (Teachers & Students)
2. Admin password inspection & special message monitoring
3. Messaging (Private DMs & Group Chats created by Admin/Teacher)
4. Grading & Student Report Cards
5. Assignments & Submissions
6. Handouts (PDF, HTML, Docs)
7. Online 4-Choice Exams with instant grading
8. Virtual Classrooms (Skyroom, Google Meet, Zoom)
9. Attendance Tracking
10. Advertising Banners Management

## CMD Commands for Windows Folder Creation
```cmd
mkdir lms_project
cd lms_project
mkdir templates
mkdir static
mkdir static\uploads
```

## Local Setup
```bash
pip install -r requirements.txt
python app.py
```

## Render.com Deployment
1. Push code to GitHub.
2. Create New Web Service on Render.com.
3. Build Command: `pip install -r requirements.txt`
4. Start Command: `gunicorn app:app`

## Mobile APK Conversion
Use PWABuilder (pwabuilder.com) or Android Studio WebView to package the Render web service URL into a native Android APK file.
