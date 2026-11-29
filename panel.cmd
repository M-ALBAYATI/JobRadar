@echo off
rem JobWatch panelini baslatir: http://localhost:8501
cd /d "%~dp0"
".venv\Scripts\python.exe" -m streamlit run jobwatch/ui/app.py --server.headless true --server.port 8501 --server.address localhost --browser.gatherUsageStats false
