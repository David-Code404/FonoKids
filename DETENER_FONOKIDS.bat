@echo off
rem Apaga todo FonoKids: pagina web, servidor de IA y base de datos (MySQL se cierra de forma ordenada para no danar los datos).
cd /d "%~dp0"
echo.
echo  === FonoKids: apagando ===
powershell -NoProfile -Command "foreach($p in 5173,8000){ Get-NetTCPConnection -LocalPort $p -State Listen -ErrorAction SilentlyContinue | ForEach-Object { Stop-Process -Id $_.OwningProcess -Force -ErrorAction SilentlyContinue } }"
echo  Pagina web y servidor: apagados.
"D:\xampp\mysql\bin\mysqladmin.exe" -u root shutdown >nul 2>&1
echo  Base de datos: apagada.
echo.
echo  LISTO. Todo apagado.
exit /b 0
