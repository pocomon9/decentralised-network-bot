@echo off
title DECENTRALISED NETWORK - LOCAL MANAGEMENT APP
color 0A
cd /d "c:\Users\HP\Documents\decentralised-network-bot"
start "" http://127.0.0.1:4444
.\.venv\Scripts\python.exe local_app\server.py
pause
