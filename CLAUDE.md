# Valle d'Aosta 3D — note per Claude

Modello 3D navigabile di tutta la Valle d'Aosta nel browser, pubblicato su GitHub Pages dal ramo `main`
(https://lennygr.github.io/vda-3d/). Risposte all'utente in italiano, sintetiche.

## Visualizzatore
- `index.html` è l'unico file del visualizzatore: three.js r170 da jsDelivr (importmap), OrbitControls,
  worker inline che decodifica i PNG di dati. Deve restare un solo file.
- Sfondo nero (scelta dell'utente); unica eccezione approvata: cielo sfumato nella modalità a piedi (pulsante Cielo). Interfaccia in italiano.
- Ogni aggiunta ha il suo pulsante: Alberi, Edifici, Ponti, Acque, Colori suolo, Nomi; nel gruppo Luce: Carta/ora/mese, Ombre, Cielo.
- Vista condivisibile nell'indirizzo: `#Est,Nord,distanza,azimut,inclinazione` (UTM ED50, EPSG:23032).
- Piè di pagina: attribuzioni Regione Autonoma Valle d'Aosta (CC BY 4.0) e contributori OpenStreetMap (ODbL). Da mantenere.

## Dati e formati
- `manifest.json`: griglia 2 m, x0=329117 y0=5093888 (centro della cella in alto a sinistra), 44174x28557 nodi, q=0.1 m.
  Livello k ha passo `2 m * 2^(9-k)`: L9 = 2 m ovunque; L10 = 1 m e L11 = 0,5 m solo dove c'è il DTM 2005 a 0,5 m.
  Tasselli da 128 celle (131x131 nodi con bordo), raggruppati 16x16 in file PNG.
  `bundles`: chiave `"ax_ay"` -> 64 cifre esadecimali di bitmask dei tasselli presenti. `base`: tasselli dei livelli < 5 in `t/base.png`.
- `t/`: terreno, codifica gerarchica (ogni tassello eredita i nodi del padre e salva solo i residui dei nodi nuovi;
  varbyte + zlib dentro PNG in scala di grigi, magic `VDA2`). Codificatori: `tools/tiles_h.py` (livelli 0-9), `tools/fine.py` (10-11).
- `c/`: classi di copertura del suolo per vertice (`VDC1`), livelli fino a 9; a 1 m e 0,5 m il visualizzatore sfuma le classi del L9.
- `f/{ax}_{ay}.png` + `features.json`: aree da 4 km (= tasselli L5) con alberi (uno per chioma, da DSM-DTM), edifici OSM con
  altezza e tetto dal DSM, fiumi/torrenti/canali e funivie (`VDF1`). Generati da `tools/features.py`.
  `tools/roofs05.py` li riscrive in `VDF2` (un byte in più per edificio: tipo di tetto 0 ignoto, 1 piano, 2 a capanna sul lato lungo,
  3 a capanna sul lato corto, 4 a padiglione) con gronda e colmo dal DSM 0,5 m dove esiste. Il visualizzatore legge VDF1 e VDF2.
  Gli edifici OSM sono spostati di circa -1,75 m E, +3 m N rispetto al DSM (trasformazione di datum): roofs05 stima lo scarto per tavola.
  Strade e ferrovie non sono geometrie: sono dipinte nelle classi del suolo (`c/`).
- `names.json`: nomi dei luoghi da OSM (comuni, frazioni, cime, colli, rifugi, bivacchi, laghi, ghiacciai) per etichette e ricerca.
  Generato da `tools/names.py` nel workflow `nomi.yml`. Formato: `{"c":[classi],"p":[[cls,E,N,quota,peso,nome,altri nomi]]}`.

- `bridges.json`: impalcati dei ponti OSM (strade, sentieri, ferrovie) con quote alle spalle e piloni, per 4 km di area nel visualizzatore.
  Generato in locale con `python3 tools/bridges.py strade.json.gz . bridges.json` (strade dal ramo `osm`; quote lette dai tasselli
  pubblicati con `tools/dtm_read.py`, circa 15 minuti). Le gallerie (tunnel, layer<0, covered) non sono dipinte né disegnate.
- `lakes.json`: laghi OSM (lake, reservoir, pond, basin) come superfici piane al livello dell'acqua (25° percentile del terreno
  dentro il lago). Generato in locale con `python3 tools/lakes.py copertura.json.gz . lakes.json` (ramo `osm`; serve shapely).
- `tools/dtm_read.py`: decodificatore Python dei tasselli `t/` (porting di quello del visualizzatore): `Pyramid('.').height(E, N)`.

## Sorgenti (CC BY 4.0, Regione Autonoma Valle d'Aosta)
- DTM 2 m: https://geoprodotti.regione.vda.it/download/DTM0508_002/DTM0508_002_UNICO.zip (2,6 GB, Deflate64: serve `unzip` di Info-ZIP).
- DSM 2 m: `DSM0508_002/DSM0508_002_000001..000914.zip` (elenco in `tools/dsm_ids.lst`).
- DTM 0,5 m (2005): `DTM05_0005/DTM05_0005_000001..000210.zip`, intestazione `XLLCENTER` (elenco in `tools/dtm05_ids.lst`).
- DSM 0,5 m (2005): `DSM05_0005/DSM05_0005_xxxxxx.zip`, stessi numeri del DTM 0,5 m (circa 15 MB l'uno).
- Il server della Regione blocca chi fa troppe richieste: massimo 3 download in parallelo.
- OpenStreetMap (ODbL) da Geofabrik (`nord-ovest-latest.osm.pbf`), convertito nel ramo `osm`
  (`osm/{copertura,acque,strade,edifici}.json.gz`, solo linee e poligoni, tag completi).

## Elaborazioni (GitHub Actions)
- `mondo.yml` (costruisci-mondo): rigenera `c/`, `f/`, `features.json` (con i tetti di roofs05) e pubblica su `main`.
- `edifici05.yml`: solo i tetti dal DSM 0,5 m su `f/`, commit sul ramo da cui parte.
- `fine.yml` (zone-0-5m): livelli 10-11 del terreno.
- `osm-gf.yml`: aggiorna il ramo `osm` da Geofabrik.
- `nomi.yml`: rigenera `names.json` sul ramo da cui parte (estratto Geofabrik + confini amministrativi).
- Cache di Actions: limite 10 GB per repository, le cache vecchie vengono rimosse.
- Dalla sessione cloud l'API Actions è limitata (elenco esecuzioni sì, cache/log no) e Geofabrik non è raggiungibile:
  l'elaborazione OSM si fa in Actions.

## Limiti
- GitHub Pages: 1 GB. Restare sotto 950 MB in tutto (t ≈ 660 MB, c ≈ 40, f ≈ 21 a dicembre 2026). Controllare prima di pubblicare:
  `du -scm t c f *.json`.
- Non rompere i formati esistenti né il sito.

## Prove
- Server locale (`python3 -m http.server`) + Playwright/Chromium headless sulle viste:
  `#368750,5066450,700,150,38` (Aosta), `#342600,5074000,5000,195,20` (Courmayeur), `#369400,5065300,260,250,35` (zona 0,5 m).
- Se jsDelivr non è raggiungibile usare una copia locale di three.js r170 solo per i test (non committarla).

## Ortofoto (punto in sospeso)
- Licenze: 2024 e 2022 Dora CC BY (ripubblicabili con attribuzione), 2012 CC BY-NC.
- Download: `mappe.regione.vda.it/pub/geonavitg/geodownload.asp?carta=ORTO2024_ED50`, tagli 1:5000; zip su geoprodotti
  `ORTO2024_ED50_005/ORTO2024_ED50_005_{tavola}.zip`, ma i numeri di tavola stanno nel servizio QDU (layer 11) che richiede un token.
- Serve un secondo repository con GitHub Pages (nome proposto `vda-3d-orto`) per lo spazio.
