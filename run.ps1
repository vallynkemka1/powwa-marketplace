# Starts the API (port 8000) in a new window and the Streamlit site (port 8501) here.
# First time only:  python -m venv .venv ; .\.venv\Scripts\pip install -r requirements.txt
$root = $PSScriptRoot
Start-Process -FilePath "$root\.venv\Scripts\python.exe" -ArgumentList "-m", "uvicorn", "app.main:app", "--port", "8000" -WorkingDirectory $root
Start-Job { Start-Sleep 4; Start-Process "http://localhost:8501" } | Out-Null
& "$root\.venv\Scripts\python.exe" -m streamlit run "$root\frontend\app.py" --server.headless true --browser.gatherUsageStats false
