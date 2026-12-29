// GROUND ELEVATION (FABDEM, 30 m) for scripts/build_water_volumes.py. Copies the elevation only; nothing is calculated here.
// For another district, change the four numbers (west, south, east, north; at least 0.01 degrees outside the outlines) and the names.
// Press Run, then click the download link in the Console.
var area = ee.Geometry.Rectangle([76.649, 8.772, 77.018, 9.096], null, false);
var tiles = ee.ImageCollection('projects/sat-io/open-datasets/FABDEM').filterBounds(area);
var elevation = tiles.mosaic().select('b1').rename('elev').toFloat();
var grid = tiles.first().select('b1').projection().getInfo();   // keeps the original pixels

var link = elevation.getDownloadURL({name: 'kollam_elevation', region: area, crs: grid.crs,
  crs_transform: grid.transform, format: 'GEO_TIFF'});
print(ui.Label('Click here to download kollam_elevation.tif', {color: 'blue'}, link));

// Backup if the link does not work: Tasks tab, press RUN. The file goes to your Google Drive.
Export.image.toDrive({image: elevation, description: 'kollam_elevation', region: area, crs: grid.crs,
  crsTransform: grid.transform, maxPixels: 1e8});
