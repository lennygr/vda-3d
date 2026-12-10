# Valle d'Aosta 3D

Modello 3D navigabile della Valle d'Aosta nel browser: https://lennygr.github.io/vda-3d/

- Terreno: DTM LiDAR a passo 2 m (voli 2005–2008), precisione 0,1 m, a livelli di dettaglio; a passo 0,5 m (DTM 2005) nei fondovalle e lungo i corsi d'acqua principali.
- Alberi: uno per chioma, posizione e altezza dal modello di superficie (DSM − DTM).
- Edifici: impronte OpenStreetMap, altezza e tetto dal DSM.
- Fiumi, torrenti, canali, laghi, ghiacciai, strade, sentieri, ferrovie e impianti a fune da OpenStreetMap.

Comandi:
- Vista «Normale», «Volo» e «Cammino». Volo: con le ali, come le elytra di Minecraft (stessa fisica: 20 passi al secondo, 1 blocco = 1 m). Si guida con lo sguardo (mouse agganciato con un clic, o trascinando; su telefono trascinando): guardando in basso si prende velocità, guardando in alto si sale perdendola; sotto i 7 m/s circa si stalla. Spazio, F, R o tasto destro (su telefono «Razzo») accendono un razzo che spinge verso i 120 km/h per circa 1,3 s. W/S o ↑/↓ beccheggio, A/D o ←/→ virata; rotella o cursore «Velocità» da ×1 (come Minecraft) a ×8. Toccando terra si atterra e si passa al cammino; contro gli edifici si urta. Cammino: ad altezza d'uomo sul terreno, gli edifici fanno da ostacolo; Maiusc per correre; spazio salta e, di nuovo in aria, apre le ali; R decolla con un razzo (su telefono joystick, «Salta» e «Razzo»). Esc o «Esci» per tornare alla vista normale.
- All'apertura la luce è fissa (da nord-ovest, come rilievo). «Ora del giorno»: giorno e ora (ora italiana) spostano il sole vero; «Luce fissa» torna alla luce iniziale. «Ombre»: ombre di terreno, edifici e alberi calcolate vicino alla telecamera, che sfumano verso il bordo dell'area coperta; spente di default con la foto aerea (che ha già le sue), accese con i colori.
- «Qualità»: Auto (di default) abbassa risoluzione, dettaglio del terreno, distanza degli alberi e ombre quando gli FPS scendono e li rialza quando c'è margine; Alta, Media e Bassa li fissano (scelta ricordata dal browser). Su telefono: niente antialiasing, dettaglio del terreno e distanza degli alberi ridotti, meno memoria per tasselli e foto.
- Con la foto aerea i tetti prendono il colore dall'ortofoto nel punto corrispondente (stessa piramide e stesso livello di dettaglio del terreno), le pareti un tono derivato dal tetto.

L'indirizzo della pagina conserva la vista (`#Est,Nord,distanza,azimut,inclinazione`, UTM ED50), quindi si può condividere.

Dati:
- DTM e DSM: Regione Autonoma Valle d'Aosta, licenza [CC BY 4.0](https://metadati.partout.it/metadata_documents/CC_BY_DTM_v2.pdf).
- Mappa: © contributori [OpenStreetMap](https://www.openstreetmap.org/copyright), licenza ODbL.
- Foto aerea (pulsante «Foto aerea» / «Colori»), servita da [vda-3d-orto](https://github.com/lennygr/vda-3d-orto): estratto dall'Ortofoto 2024 di proprietà della Regione Autonoma Valle d'Aosta – licenza [CC BY-NC 4.0](https://creativecommons.org/licenses/by-nc/4.0/deed.it) – modificata (ricampionata, ritagliata e compressa per la visualizzazione 3D).

Strumenti in `tools/` (`orto_*`: elaborazione dell'ortofoto, workflow `orto-*`); i livelli `c/` (suolo) e `f/` (alberi, edifici, acque) sono generati dal workflow `costruisci-mondo`.
