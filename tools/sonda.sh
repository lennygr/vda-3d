#!/bin/bash
p(){ echo "$(curl -sL -m 60 -o /tmp/o -w '%{http_code} %{size_download} %{content_type}' "$1") $1"; }
for t in w50040 w50540 w50035 w50535 w50045 w50545 w50050 w50550; do p https://tinitaly.pi.ingv.it/data_1.1/${t}_s10/${t}_s10.zip; done
p https://copernicus-dem-30m.s3.amazonaws.com/Copernicus_DSM_COG_10_N45_00_E008_00_DEM/Copernicus_DSM_COG_10_N45_00_E008_00_DEM.tif
caps(){ p "$1"; grep -oiE '<(Name|Title|AccessConstraints|Fees)>[^<]{1,200}' /tmp/o | head -${2:-25}; }
caps "http://wms.pcn.minambiente.it/ogc?map=/ms_ogc/WMS_v1.3/raster/ortofoto_colore_12.map&service=WMS&request=GetCapabilities&version=1.3.0"
caps "https://opengis.csi.it/mp/regp_agea_2018?service=WMS&request=GetCapabilities&version=1.3.0"
caps "https://opengis.csi.it/mp/regp_agea_2015?service=WMS&request=GetCapabilities&version=1.3.0"
caps "https://www.cartografia.servizirl.it/arcgis2/services/BaseMap/ortofoto2021UTM32N/ImageServer/WMSServer?service=WMS&request=GetCapabilities"
caps "https://tiles.maps.eox.at/wms?service=WMS&request=GetCapabilities&version=1.1.1" 60
