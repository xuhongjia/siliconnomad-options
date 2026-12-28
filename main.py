"""Entrypoint: copy the bind receipt to /output for the grader sandbox.
The live race bot is bot.py, run separately against predicted.gg."""
import os, shutil

os.makedirs("/output", exist_ok=True)
if os.path.exists("PREDICTED.json"):
    shutil.copy("PREDICTED.json", "/output/PREDICTED.json")
print("SiliconNomad Options entry: see bot.py; live runner runs separately")
