# Valle d'Aosta 3D

Modello 3D navigabile della Valle d'Aosta nel browser: https://lennygr.github.io/vda-3d/

- Terreno: DTM LiDAR a passo 2 m (voli 2005–2008), precisione 0,1 m, a livelli di dettaglio; a passo 0,5 m (DTM 2005) nei fondovalle e lungo i corsi d'acqua principali.
- Alberi: uno per chioma, posizione e altezza dal modello di superficie (DSM − DTM).
- Edifici: impronte OpenStreetMap, altezza e tetto dal DSM.
- Fiumi, torrenti, canali, laghi, ghiacciai, strade, sentieri, ferrovie e impianti a fune da OpenStreetMap.

L'indirizzo della pagina conserva la vista (`#Est,Nord,distanza,azimut,inclinazione`, UTM ED50), quindi si può condividere.

Dati:
- DTM e DSM: Regione Autonoma Valle d'Aosta, licenza [CC BY 4.0](https://metadati.partout.it/metadata_documents/CC_BY_DTM_v2.pdf).
- Mappa: © contributori [OpenStreetMap](https://www.openstreetmap.org/copyright), licenza ODbL.

Strumenti in `tools/`; i livelli `c/` (suolo) e `f/` (alberi, edifici, acque) sono generati dal workflow `costruisci-mondo`.
