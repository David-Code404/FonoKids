@echo off
rem Enciende todo FonoKids con un doble clic: base de datos (MySQL de XAMPP), servidor (modelos de IA) y página web. Al final abre el navegador.
rem Uso:  INICIAR_FONOKIDS.bat            (abre el navegador al terminar)
rem       INICIAR_FONOKIDS.bat nonavegador (sin abrir el navegador)
cd /d "%~dp0"
echo.
echo  === FonoKids: encendiendo ===

rem --- 1. MySQL (solo si no esta encendido)
netstat -ano | findstr ":3306 " | findstr LISTENING >nul
if errorlevel 1 (
  echo  [1/3] Encendiendo la base de datos...
  start "FonoKids - MySQL" /min "D:\xampp\mysql\bin\mysqld.exe" --defaults-file="D:\xampp\mysql\bin\my.ini" --standalone
) else (
  echo  [1/3] Base de datos: ya estaba encendida.
)
ping -n 6 127.0.0.1 >nul

rem --- 2. Servidor (carga los modelos: tarda 1 o 2 minutos la primera vez)
netstat -ano | findstr ":8000 " | findstr LISTENING >nul
if errorlevel 1 (
  echo  [2/3] Encendiendo el servidor de IA...
  start "FonoKids - servidor" /min cmd /c ".venv-fonokids\Scripts\python.exe -u server\main.py"
) else (
  echo  [2/3] Servidor: ya estaba encendido.
)

rem --- 3. Pagina web
netstat -ano | findstr ":5173 " | findstr LISTENING >nul
if errorlevel 1 (
  echo  [3/3] Encendiendo la pagina web...
  start "FonoKids - web" /min cmd /c "cd web && npm run dev"
) else (
  echo  [3/3] Pagina web: ya estaba encendida.
)

echo.
echo  Esperando a que los modelos terminen de cargar (1 o 2 minutos)...
set /a intentos=0
:espera
set /a intentos+=1
if %intentos% gtr 60 goto falla
curl -s -m 3 http://localhost:8000/evaluacion/estado | findstr /r /c:"modelo_audio.:true" >nul
if not errorlevel 1 goto listo
ping -n 6 127.0.0.1 >nul
goto espera

:listo
echo.
echo  LISTO. FonoKids esta encendido:  http://localhost:5173
echo  (Para apagar todo: DETENER_FONOKIDS.bat)
if /i not "%1"=="nonavegador" start "" http://localhost:5173
exit /b 0

:falla
echo.
echo  El servidor no respondio a tiempo. Revisa la ventana "FonoKids - servidor".
exit /b 1
