import test from "node:test";
import { silabas } from "../src/fonemas.js";
import assert from "node:assert/strict";
import { armarResultados, describirError, sacarNombre, armarResumenParaIA, armarEventos, armarImportante, formatoTiempo, fraseConPalabra, sonidosMarcados, agruparEventos } from "../src/resultados.js";

test("separa sonidos con posible problema, para revisar, bien y no observados", () => {
  const h = [
    { palabra: "luna", fonema: "l", estado: "posible_sustitucion", errores: [{ tipo: "sustitucion", esperado: "l", producido: "d", objetivo: true }] },
    { palabra: "perro", fonema: "r", estado: "requiere_revision", errores: [] },
    { palabra: "sol", fonema: "s", estado: "correcta", errores: [] },
  ];
  const r = armarResultados(h, ["r", "l", "s", "p", null]);
  assert.deepEqual(r.problemas.map((x) => x.nombre), ["L"]);
  assert.deepEqual(r.revisar.map((x) => x.nombre), ["R fuerte (RR)"]);
  assert.deepEqual(r.bien.map((x) => x.nombre), ["S"]);
  assert.deepEqual(r.noObservados.map((x) => x.nombre), ["P"]);
});

test("cada sonido con problema trae qué se oyó, una pista de boca y palabras para practicar", () => {
  const r = armarResultados([{ palabra: "luna", fonema: "l", estado: "posible_sustitucion", errores: [{ tipo: "sustitucion", esperado: "l", producido: "d", objetivo: true }] }], ["l"]);
  const s = r.problemas[0];
  assert.match(s.detalles[0].texto, /se oyó \/d\/ en lugar de \/l\//);
  assert.ok(s.pista && s.pista.texto);
  assert.ok(s.practicar.length >= 3);
});

test("describe cada tipo de error con palabras simples", () => {
  assert.match(describirError({ tipo: "omision", esperado: "r" }), /no se oyó/);
  assert.match(describirError({ tipo: "adicion", producido: "e" }), /se agregó/);
  assert.match(describirError({ tipo: "distorsion", esperado: "s" }), /distorsionado/);
});

test("saca el nombre de lo que dijo el niño", () => {
  assert.equal(sacarNombre("Me llamo ana"), "Ana");
  assert.equal(sacarNombre("mi nombre es Juan Pablo"), "Juan");
  assert.equal(sacarNombre("soy Lucía."), "Lucía");
  assert.equal(sacarNombre("Pedro"), "Pedro");
  assert.equal(sacarNombre(""), "");
});

test("la opinión de la cámara (TCN + Conformer) se suma al sonido y se dice con palabras simples", async () => {
  const { textoCamara } = await import("../src/resultados.js");
  assert.match(textoCamara(0.9), /correcta/);
  assert.match(textoCamara(0.2), /distinta/);
  assert.match(textoCamara(0.5), /no está segura/);
  const r = armarResultados([{ palabra: "gato", objetivo: "gato", fonema: "g", estado: "correcta", errores: [], camara: { prob_correcto: 0.9 } }], ["g"]);
  assert.equal(r.bien[0].camaras.length, 1);
  assert.match(r.bien[0].camaras[0].texto, /90 %/);
});

test("el resumen para la IA trae solo datos medidos: sonido, palabra, esperado, oído, errores y cámara", () => {
  const h = [{ palabra: "luna", objetivo: "luna", fonema: "l", estado: "posible_sustitucion", esperado_ipa: "l u n a", producido_ipa: "d u n a",
    errores: [{ tipo: "sustitucion", esperado: "l", producido: "d", score_gop: -6.1 }], camara: { prob_correcto: 0.2 } }];
  const r = armarResumenParaIA(h, ["l", "s"], [{ apertura: 0.5 }], 7);
  assert.equal(r.sonidos[0].resultado, "posible sustitución");
  assert.equal(r.sonidos[0].datos[0].errores[0].score_gop, -6.1);
  assert.equal(r.sonidos[0].datos[0].camara, 0.2);
  assert.deepEqual(r.no_observados, ["S"]);
  assert.equal(r.boca, 0.5);
});

test("una palabra dicha mal e identificada por los sonidos se explica: qué se oyó, qué se esperaba y a qué palabra se parece", () => {
  const h = [{ palabra: "pera", objetivo: "pera", fonema: "ɾ", estado: "posible_omision", via: "sonidos", alternativas: ["naranja"],
    esperado_ipa: "p e ɾ a", producido_ipa: "p e a", errores: [{ tipo: "omision", esperado: "ɾ", producido: null, objetivo: true, score_gop: -9 }] }];
  const r = armarResultados(h, ["ɾ"]);
  const textos = r.problemas[0].detalles.map((d) => d.texto).join(" | ");
  assert.match(textos, /se oyó \/p e a\/ y se esperaba \/p e ɾ a\//);
  assert.match(textos, /naranja/);
  assert.match(textos, /no se oyó el sonido \/ɾ\//);
  assert.equal(armarResumenParaIA(h, ["ɾ"]).sonidos[0].datos[0].via, "sonidos");
});

const H = (palabra, fonema, estado, errores, t, confiable = true) => ({ palabra, fonema, estado, errores, t_inicio: t, t_fin: t + 0.4, confiable, esperado_ipa: "x", producido_ipa: "y", via: "archivo" });

test("los errores salen ordenados por momento, sin repetirse y sin acusar al niño por palabras que el reconocedor inventó", () => {
  const h = [
    H("cucaracha", "k", "posible_sustitucion", [{ tipo: "sustitucion", esperado: "ɾ", producido: "d", objetivo: true }], 12.5),
    H("cucaracha", "ɾ", "posible_sustitucion", [{ tipo: "sustitucion", esperado: "ɾ", producido: "d", objetivo: true }], 12.5),     // mismo error, otro sonido
    H("donde", "d", "posible_omision", [{ tipo: "omision", esperado: "d", producido: null, objetivo: true }], 3.2),
    H("aboapultaeuorea", "p", "posible_sustitucion", [{ tipo: "sustitucion", esperado: "p", producido: "b", objetivo: true }], 20, false),    // palabra inventada
    H("siete", "s", "posible_sustitucion", [{ tipo: "sustitucion", esperado: "i", producido: "ʝ", objetivo: true }], 1.9),                  // «i» no se vigila
  ];
  const ev = armarEventos(h);
  assert.deepEqual(ev.map((e) => e.palabra), ["donde", "cucaracha"]);
  assert.equal(ev[0].t, 3.2);
  assert.match(ev[1].texto, /se oyó \/d\/ en lugar de \/ɾ\//);
});

test("lo que más importa: el sonido con más errores primero, los que salieron bien aparte y las palabras no medidas contadas", () => {
  const h = [
    H("pera", "ɾ", "posible_omision", [{ tipo: "omision", esperado: "ɾ", producido: null, objetivo: true }], 1),
    H("loro", "ɾ", "posible_sustitucion", [{ tipo: "sustitucion", esperado: "ɾ", producido: "d", objetivo: true }], 2),
    H("dado", "d", "posible_omision", [{ tipo: "omision", esperado: "d", producido: null, objetivo: true }], 3),
    H("sol", "s", "correcta", [], 4),
    H("layuyila", "l", "requiere_revision", [], 5, false),
  ];
  const r = armarImportante(h, armarEventos(h));
  assert.equal(r.problemas[0].nombre, "R suave");
  assert.equal(r.problemas[0].errores, 2);
  assert.deepEqual(r.bien, ["S"]);
  assert.equal(r.dudosas, 1);
  assert.ok(r.problemas[0].practicar.length >= 3);
});

test("formatea el tiempo como minutos:segundos", () => {
  assert.equal(formatoTiempo(75.4), "1:15");
  assert.equal(formatoTiempo(3), "0:03");
  assert.equal(formatoTiempo(null), "");
});

test("la frase se muestra con la palabra aparte y solo unas palabras alrededor", () => {
  const f = fraseConPalabra("me gusta mucho el perro grande y la naranja dulce de mi casa", "naranja", 3);
  assert.equal(f.palabra, "naranja");
  assert.equal(f.antes, "grande y la");
  assert.equal(f.despues, "dulce de mi");
  assert.ok(f.cortaAntes && f.cortaDespues);
  assert.equal(fraseConPalabra("hola", "hola").antes, "");
});

test("marca en qué sonido falló: el esperado por su posición y el oído por lo que se dijo", () => {
  const m = sonidosMarcados({ esperado_ipa: "k u k a ɾ a", oido: "k u k a d a", indice: 4, producido: "d" });
  assert.deepEqual(m.debia.filter((x) => x.mal).map((x) => x.s), ["ɾ"]);
  assert.deepEqual(m.oyo.filter((x) => x.mal).map((x) => x.s), ["d"]);
  const o = sonidosMarcados({ esperado_ipa: "p e ɾ a", oido: "p e a", indice: 2, producido: null });
  assert.equal(o.oyo.filter((x) => x.mal).length, 0);              // una omisión no tiene sonido oído que marcar
});

test("los errores traen la frase y la posición del sonido", () => {
  const h = [{ palabra: "donde", fonema: "d", estado: "posible_omision", frase: "y donde esta", t_inicio: 2, t_fin: 2.4, confiable: true, esperado_ipa: "d o n d e", producido_ipa: "o n d e",
    errores: [{ tipo: "omision", esperado: "d", producido: null, objetivo: true, indice: 0 }] }];
  const e = armarEventos(h)[0];
  assert.equal(e.frase, "y donde esta");
  assert.equal(e.indice, 0);
});

test("una palabra con dos errores sale en UNA tarjeta, con los dos sonidos marcados y los tipos en términos clínicos", () => {
  const h = [
    { palabra: "cucaracha", fonema: "ɾ", estado: "posible_sustitucion", frase: "una cucaracha", t_inicio: 14.1, t_fin: 14.7, confiable: true, esperado_ipa: "k u k a ɾ a tʃ a", producido_ipa: "k u k a d a t a",
      errores: [{ tipo: "sustitucion", esperado: "ɾ", producido: "d", objetivo: true, indice: 4, posicion: "medial" }] },
    { palabra: "cucaracha", fonema: "tʃ", estado: "posible_sustitucion", frase: "una cucaracha", t_inicio: 14.1, t_fin: 14.7, confiable: true, esperado_ipa: "k u k a ɾ a tʃ a", producido_ipa: "k u k a d a t a",
      errores: [{ tipo: "sustitucion", esperado: "tʃ", producido: "t", objetivo: true, indice: 6, posicion: "medial" }] },
  ];
  const g = agruparEventos(armarEventos(h));
  assert.equal(g.length, 1);
  assert.equal(g[0].errores.length, 2);
  assert.equal(g[0].errores[0].tipoES, "Sustitución");
  assert.equal(g[0].errores[0].posicionES, "medio de palabra");
  const m = sonidosMarcados(g[0]);
  assert.deepEqual(m.debia.filter((x) => x.mal).map((x) => x.s), ["ɾ", "tʃ"]);
  assert.deepEqual(m.oyo.filter((x) => x.mal).map((x) => x.s), ["d", "t"]);
});

test("lo que más importa trae el porcentaje de palabras con error de cada sonido", () => {
  const h = [
    { palabra: "pera", fonema: "ɾ", estado: "posible_omision", confiable: true, t_inicio: 1, errores: [{ tipo: "omision", esperado: "ɾ", producido: null, objetivo: true, indice: 2 }] },
    { palabra: "loro", fonema: "ɾ", estado: "correcta", confiable: true, t_inicio: 2, errores: [] },
  ];
  const r = armarImportante(h, armarEventos(h));
  assert.equal(r.problemas[0].porcentaje, 50);
});

test("la distorsión de la S dice qué se oyó (sh, ch o th)", () => {
  assert.match(describirError({ tipo: "distorsion", esperado: "s", producido: "tɕ" }), /«ch»/);
  assert.match(describirError({ tipo: "distorsion", esperado: "s", producido: "ʃ" }), /«sh»/);
  assert.match(describirError({ tipo: "distorsion", esperado: "s", producido: "θ" }), /th/);
  assert.match(describirError({ tipo: "distorsion", esperado: "r" }), /sonó distorsionado/);
});

test("separa las palabras en sílabas para mostrarle al niño cómo se dicen", () => {
  const casos = { luna: "lu-na", zapato: "za-pa-to", serpiente: "ser-pien-te", perro: "pe-rro", sandía: "san-dí-a", mariposa: "ma-ri-po-sa", flauta: "flau-ta", arete: "a-re-te",
    collar: "co-llar", león: "le-ón", chancho: "chan-cho", plátano: "plá-ta-no", queso: "que-so", sol: "sol" };
  for (const [p, e] of Object.entries(casos)) assert.equal(silabas(p).join("-"), e, p);
});

test("frase subida: «pedo» se marca mal y se dice que debió ser «perro»", async () => {
  const { armarFrasesArchivo } = await import("../src/resultados.js");
  const frase = "el pedo corre por el parque";
  const h = (palabra, estado, extra = {}) => ({ objetivo: palabra, palabra, fonema: "r", estado, frase, confiable: true, t_inicio: 1.2, t_fin: 1.6, errores: [], ...extra });
  const hs = [
    h("perro", "posible_sustitucion", { dicha: "pedo", esperado_ipa: "p e r o", producido_ipa: "p e d o", errores: [{ indice: 2, posicion: "medial", esperado: "r", producido: "d", tipo: "sustitucion", objetivo: true }] }),
    h("parque", "correcta", { fonema: "p", t_inicio: 2.3, t_fin: 2.8 }),
  ];
  const [f] = armarFrasesArchivo(hs);
  const pedo = f.palabras.find((x) => x.w === "pedo");
  assert.equal(pedo.estado, "mal");
  assert.equal(pedo.quiso, "perro");
  assert.equal(pedo.tipo, "sustitucion");
  assert.equal(f.palabras.find((x) => x.w === "parque").estado, "bien");
  assert.equal(f.palabras.find((x) => x.w === "corre").estado, "sin_medir");
});
