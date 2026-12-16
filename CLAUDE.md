# Nord del Piemonte 3D — note per Claude

Modello 3D navigabile nel browser del nord del Piemonte (province di Verbano-Cusio-Ossola, Novara, Biella, Vercelli),
fatto come la Valle d'Aosta 3D (repository lennygr/vda-3d, ramo main + prova-elytra + claude/vda-edifici).
Risposte all'utente in italiano, sintetiche. Uso personale, non commerciale.

## Dove sta il lavoro (dicembre 2026)
La sessione che ha avviato il progetto non poteva creare repository, quindi tutto vive per ora in rami di lennygr/vda-3d,
senza toccare `main` (il sito della Valle d'Aosta):
- `piemonte`: sorgenti (visualizzatore in `web/`, strumenti in `tools/`, workflow `pn-*` in `.github/workflows/`).
- `piemonte-sito`: sito pronto (index.html, manifest.json, t/, c/, f/, features.json, names.json, lakes.json, bridges.json).
- `piemonte-orto`: piramide delle foto aeree (orto.json + <k>/<ax>_<ay>/<tx>_<ty>.webp).
- `piemonte-log`: log e riepiloghi dei workflow (la sessione cloud non legge i log di Actions).
Passaggio a GitHub Pages quando esistono i repository `piemonte-nord-3d` e `piemonte-nord-3d-orto`: push di
`piemonte-sito` su main del primo e di `piemonte-orto` su main del secondo, Pages da main /(root), poi in index.html
`<meta name="pn-orto" content="https://lennygr.github.io/piemonte-nord-3d-orto/">` (oggi le foto si cercano in `orto/`).

## Dati
- DTM 5 m: Regione Piemonte, Ripresa aerea ICE 2009-2011 (LiDAR), CC BY 4.0, EPSG:32632. Fogli IGM 1:50.000 in zip
  (`https://www.datigeo-piem-download.it/static/regp01/DTM5_ICE/RIPRESA_AEREA_ICE_2009_2011_DTM-SDO_CTR_FOGLI50-<n>-EPSG32632-TIF.zip`),
  trovati con GetFeatureInfo sul servizio di scarico (layer `scDTM5ICE`). Il WCS dà solo interi a 16 bit (metri): non usarlo.
- DSM: non scaricabile online (solo su richiesta). Alberi: altezza delle chiome Meta/WRI 1 m (CC BY 4.0, tile zoom 9 su
  dataforgood-fb-data S3) -> pseudo-DSM; dove manca, alberi sintetici nei boschi OSM. Edifici: OSM, altezza da tag o per tipo.
- Foto aeree: ICE 2009-2011 RGB dal WMS `https://geomap.reteunitaria.piemonte.it/mapproxy/service` layer `rp_ortofoto_2010`
  (CC BY 4.0). AGEA 2024 (opengis.csi.it, dichiarata CC BY 4.0) non risponde dai runner di GitHub.
- OSM: estratto Piemonte di download.openstreetmap.fr (Geofabrik da Actions va a 0,7 MB/s). Valais e Ticino per le cime di confine.
- BDTRE 2025 (Regione Piemonte, CC BY 4.0) scaricabile per gruppi di comuni (GPKG) dal layer `scBD3grComuni`: possibile fonte
  futura per le altezze degli edifici (unità volumetriche).

## Griglia e formati
- Come Valle d'Aosta (vedi CLAUDE.md di vda-3d ramo claude/vda-edifici), ma cella 5 m al livello 9, `crs` EPSG:32632,
  x0/y0 = centro della cella in alto a sinistra (possono avere decimali). Livelli 0-9.
- f/: aree da 16x16 tasselli L9 (10,24 km). Coordinate locali in unità `features.json.u` = 0,25 m (Valle d'Aosta 0,1 m),
  offset `off` unità. Il visualizzatore le legge da features.json.
- Foto: 512 px per tassello (L9 = 1,25 m), formato da `orto.json.fmt` (webp).

## Workflow (Actions, ramo piemonte)
pn-sonda (prove delle fonti) -> pn-terreno (confini, DTM, t/, cache `pn-grid-v1-*`) -> pn-chiome (cache `pn-chm-v1-*`)
-> pn-mondo (c/, f/, nomi, laghi, ponti) ; pn-orto (foto) ; pn-web (solo index.html). Partono con un push dei loro file.
Al massimo 3 richieste in parallelo verso i server della Regione.

## Visualizzatore
`web/build.py` genera `web/index.html` dal visualizzatore della Valle (src/base.html = prova-elytra) con sostituzioni
verificate e le parti portate da claude/vda-edifici (src/port_*.js). Sfondo nero, interfaccia in italiano, un solo file.

## Stato al 16/12/2026 (notte)
- Fatto su Actions: terreno 5 m (24 fogli, 6.735 km² validi, t/ 128 MB), mondo (460.798 edifici, ~13,9 milioni di alberi
  dalle chiome Meta, 5.146 nomi, 1.759 laghi con il Lago Maggiore completato dall'API OSM, 10.505 ponti; c/+f/ ~80 MB),
  foto aeree ICE 2009-2011 (piemonte-orto, 1.084 MB: L9 814 MB) — sito senza foto 208 MB.
- Prove headless (ramo piemonte-log, prove/bb52439): 12 viste pc/telefono senza errori JS e senza 404.
- Anteprima pubblicata come artifact privato su claude.ai (senza foto, per i limiti di caricamento):
  https://claude.ai/artifact/RN8HQ31VW6tv98Do8PwvM6 (slug c54e6f65-4378-4509-99cb-0ab27b6d48b1).
- Manca: i repository per GitHub Pages (l'utente li crea: piemonte-nord-3d, piemonte-nord-3d-orto, piemonte-nord-3d-orto2),
  poi `tools/pn_pages.sh` da una sessione che può fare push su di essi, e Pages (main, /root) su tutti e tre.
- Migliorie possibili: altezze edifici dal BDTRE (unità volumetriche), DTM 1 m MASE PST (fiumi e laghi), terreno oltre
  confine (Lombardia/Svizzera) intorno al Lago Maggiore, foto AGEA 2024 se un giorno raggiungibile.
