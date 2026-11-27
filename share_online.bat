@echo off
title HouseTax - Share Online (Public Link)
cd /d "%~dp0"

echo ===================================================================
echo   HouseTax - Instant Public Link for Any Phone or Laptop
echo ===================================================================
echo.
echo 1. Ensuring local HouseTax server is active...
start "" http://127.0.0.1:5000
start /b python app.py

echo.
echo 2. Generating your secure public HTTPS link...
echo.
echo -------------------------------------------------------------------
echo  Look for the line below that says:
echo  https://xxxx.app.lhr.life
echo.
echo  Share that https link with ANYONE on their mobile phone or laptop!
echo -------------------------------------------------------------------
echo.
echo (Keep this window open while sharing. Press Ctrl+C when done)
echo.

ssh -o StrictHostKeyChecking=no -R 80:127.0.0.1:5000 nokey@localhost.run
pause
