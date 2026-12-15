"""Launcher: keeps the old Streamlit entry point working and starts the v2.1 app."""
import runpy

runpy.run_path("app.py", run_name="__main__")
