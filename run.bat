@echo off
REM The Drunk AI Bar Fight — one-click local launcher (Windows)
cd /d "%~dp0"
if not exist ".venv" (
    echo Creating virtual environment...
    python -m venv .venv
)
call .venv\Scripts\activate
echo Installing requirements...
pip install -r requirements.txt
echo Setting up the bar...

python manage.py makemigrations
python manage.py migrate
python manage.py setup_bar
echo Opening the bar. Login: admin / admin123
python manage.py runserver
pause
