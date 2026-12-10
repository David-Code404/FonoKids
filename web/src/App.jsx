import { useEffect, useState } from "react";
import ConversacionScreen from "./screens/ConversacionScreen.jsx";
import EtiquetarScreen from "./screens/EtiquetarScreen.jsx";
import DemoScreen from "./screens/DemoScreen.jsx";
import DemoCharlaScreen from "./screens/DemoCharlaScreen.jsx";
import "./screens/tema-pro.css";

// FonoKids es una CONVERSACIÓN guiada con el niño (no un juego):
//   #/            imágenes habladas con Foni (o una grabación) y, al final, el informe de errores.
//   #/demo        demostración con datos sintéticos (voz sintética + videos del proyecto) para probar el informe sin micrófono ni cámara.
//   #/etiquetar   pantalla del docente para ponerle la etiqueta real a las grabaciones.
// (El juego anterior se quitó del proyecto; hay una copia en D:\backups\FonoKids_juego_*.)
export default function App() {
  const [hash, setHash] = useState(window.location.hash);
  useEffect(() => {
    const alCambiar = () => setHash(window.location.hash);
    window.addEventListener("hashchange", alCambiar);
    return () => window.removeEventListener("hashchange", alCambiar);
  }, []);
  if (hash === "#/etiquetar") return <EtiquetarScreen />;
  if (hash === "#/demo") return <DemoScreen />;
  if (hash === "#/demo-charla") return <DemoCharlaScreen />;
  return <ConversacionScreen />;
}
