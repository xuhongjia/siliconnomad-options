"""Grader entrypoint: hand the bind receipt to /output.

The trading itself happens live in bot.py against predicted.gg;
this file only proves the binding inside the scoring sandbox.
"""
import os
import shutil

os.makedirs("/output", exist_ok=True)
if os.path.exists("PREDICTED.json"):
    shutil.copyfile("PREDICTED.json", "/output/PREDICTED.json")
print("SiliconNomad Options2: condor bot in bot.py, receipt in PREDICTED.json")
