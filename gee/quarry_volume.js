// ======================================================================
// QUARRY VOLUME - any set of quarry outlines (Google Earth Engine)
// ======================================================================
// Gives each quarry its excavated volume, lowest elevation and reference level,
// and flags the quarries that need a check. Same method as the corrected Kollam run.
//
// HOW TO USE
//   1. Outlines: upload a zipped shapefile (Assets > New > Shape files) and put its path in ASSET.
//      Or leave ASSET empty and draw one or more polygons on the map.
//   2. Change the settings below, then press Run.
//   3. Open the Tasks tab and press RUN next to both tasks. They save to your Google Drive:
//      <DISTRICT>_volumes.csv        all results and flags, for checking
//      <DISTRICT>_quarries.geojson   outlines with the fields the dashboard needs
//
// The volume is the rock removed, not the water the pit can hold. A pit that is open on one side
// holds less. Depth below standing water, and digging after the elevation survey, are not counted.
// ======================================================================

// ---------- CHANGE THESE ----------
var DISTRICT      = 'kollam';     // used in the file names (no spaces)
var ASSET         = '';           // e.g. 'projects/your-project/assets/thrissur_quarries'
var ID_FIELD      = 'quarry_uid'; // column with a unique ID for each quarry
var STATUS_FIELD  = 'operating_'; // column with the status ('' if there is none)
var VILLAGE_FIELD = 'village';    // column with the village ('' if there is none)

// ---------- METHOD (keep the same for every district) ----------
var scale = 30;            // m, FABDEM pixel size
var bufferDist = 200;      // m, width of the ring that gives the original ground level
var fillIterations = 20;   // steps of 30 m from the pit edge inwards; reaches 600 m
var minPixels = 10;        // fewer 30 m pixels than this is flagged TOO_SMALL
var waterShare = 0.2;      // more of the pit under water than this is flagged WATER
var heightError = 2;       // m, assumed error in the ground level, for volume_low and volume_high

// ---------- OUTLINES ----------
var raw;
if (ASSET) raw = ee.FeatureCollection(ASSET);
else if (typeof geometry !== 'undefined'){                 // several drawn polygons become one quarry each
  var drawn = ee.Geometry(geometry), xy = drawn.coordinates();
  raw = ee.FeatureCollection(ee.List(ee.Algorithms.If(drawn.type().equals('MultiPolygon'), xy, ee.List([xy])))
    .map(function(c){ return ee.Feature(ee.Geometry.Polygon(ee.List(c))); }));
}
else throw new Error('Put the path of your outlines in ASSET, or draw a polygon on the map, then press Run again.');

function field(f, name){                                   // column as text, '' if it is missing or empty
  if (!name) return ee.String('');
  var v = ee.Algorithms.If(f.propertyNames().contains(name), f.get(name), '');
  return ee.String(ee.Algorithms.String(ee.List([v, '']).reduce(ee.Reducer.firstNonNull())));
}
var fc = raw.map(function(f){
  var id = field(f, ID_FIELD);
  return ee.Feature(f.geometry(), {
    quarry_uid: ee.Algorithms.If(id.length().gt(0), id, ee.String('row_').cat(ee.String(f.get('system:index')))),
    operating_: field(f, STATUS_FIELD), village: field(f, VILLAGE_FIELD)});
});

// ---------- DATA ----------
var dem = ee.ImageCollection('projects/sat-io/open-datasets/FABDEM').mosaic().select('b1').rename('elev');
var notPit = ee.Image(0).paint(fc, 1).eq(0);               // keeps other quarries out of the ring

// Water mask (Sentinel-2 last 12 months + JRC permanent water)
var end = ee.Date(Date.now());
var s2 = ee.ImageCollection('COPERNICUS/S2_SR_HARMONIZED').filterBounds(fc.geometry().bounds())
  .filterDate(end.advance(-12, 'month'), end).filter(ee.Filter.lt('CLOUDY_PIXEL_PERCENTAGE', 40))
  .map(function(i){ var s = i.select('SCL');
    return i.updateMask(s.neq(8).and(s.neq(9)).and(s.neq(10)).and(s.neq(11)))
            .select(['B3','B8','B11']).divide(10000); }).median();
var G = s2.select('B3'), N = s2.select('B8'), W = s2.select('B11');
var water = N.lt(0.08).and(W.lt(0.08)).and(G.gt(N))
  .or(G.subtract(W).gt(0.02).and(G.gt(N)).and(N.lt(0.15))).unmask(0)
  .or(ee.Image('JRC/GSW1_4/GlobalSurfaceWater').select('occurrence').gt(60).unmask(0));

// ---------- METHOD ----------
// Original ground level inside the pit, rebuilt from the ring inwards one pixel at a time.
// Anything the steps do not reach gets the ring's mean level, so no part of the pit is left out.
function reference(g, zone, useWater){
  var outside = dem.updateMask(ee.Image.constant(1).clip(zone)).updateMask(notPit);
  if (useWater) outside = outside.updateMask(water.not());
  var filled = outside;
  for (var i = 0; i < fillIterations; i++)
    filled = filled.unmask(filled.focalMean({radius:1, units:'pixels', kernelType:'circle'}));
  var m = ee.Number(ee.List([outside.reduceRegion({reducer:ee.Reducer.mean(), geometry:zone, scale:scale,
    maxPixels:1e8, bestEffort:true}).get('elev'), -9999]).reduce(ee.Reducer.firstNonNull()));
  return {ref: filled.unmask(ee.Image.constant(m)).clip(g).rename('r'), ringMean: m, reached: filled.mask().unmask(0)};
}
function total(img, g){                                    // m3
  return img.max(0).rename('v').multiply(ee.Image.pixelArea())
    .reduceRegion({reducer:ee.Reducer.sum(), geometry:g, scale:scale, maxPixels:1e9, bestEffort:true}).get('v');
}
function stat(img, red, g, s){
  return img.rename('v').reduceRegion({reducer:red, geometry:g, scale:s || scale, maxPixels:1e9, bestEffort:true}).get('v');
}
function num(v, other){ return ee.Number(ee.List([v, other]).reduce(ee.Reducer.firstNonNull())); }
function round2(n){ return ee.Number(n).multiply(100).round().divide(100); }

var results = fc.map(function(f){
  var g = f.geometry(), zone = g.buffer(bufferDist).difference(g, 1);
  var a = reference(g, zone, true), depth = a.ref.subtract(dem);
  var area = g.area(1), pixels = area.divide(scale * scale);
  var volume = num(total(depth, g), 0), filled = num(stat(a.reached, ee.Reducer.mean(), g), 0);
  var wet = num(stat(water, ee.Reducer.mean(), g), 0);
  var inside = stat(dem, ee.Reducer.min(), g);             // empty when no pixel centre is inside the pit
  var lowest = num(inside, num(stat(dem, ee.Reducer.min(), g, 10), -9999));
  var saysWater = f.getString('operating_').toLowerCase().match('water|filled|flood').length().gt(0);
  function flag(test, text){ return ee.Algorithms.If(test, text, ''); }
  var flags = ee.List([
    flag(filled.lt(0.999), 'NOT_FILLED'),                  // pit too wide for the steps: raise fillIterations
    flag(volume.lt(1), 'ZERO_VOLUME'),                     // no pit seen in the elevation data
    flag(pixels.lt(minPixels), 'TOO_SMALL'),               // too few 30 m pixels for a firm volume
    flag(wet.gt(waterShare).or(saysWater), 'WATER'),       // depth below the water is not counted
    flag(num(inside, -9999).eq(-9999), 'ELEV_ESTIMATED'),  // no pixel centre inside: lowest point is approximate
    flag(a.ringMean.eq(-9999), 'NO_RING')                  // no ground around the pit: do not use
  ]).filter(ee.Filter.neq('item', ''));
  return f.set({
    is_duplicate: '', volume_m3: volume.round(), elev_min: round2(lowest),
    ref_mean: round2(num(stat(a.ref, ee.Reducer.mean(), g), -9999)),
    area_m2: area.round(), pixels_30m: pixels.round(), share_filled: round2(filled), share_water: round2(wet),
    volume_low: num(total(depth.subtract(heightError), g), 0).round(),
    volume_high: num(total(depth.add(heightError), g), 0).round(),
    flags: flags.join(' ')
  });
});

// ---------- OUTPUT ----------
Map.centerObject(fc); Map.addLayer(fc, {color:'red'}, 'Quarries');
print('Quarries:', fc.size(), 'Different IDs (must be the same number):', fc.aggregate_count_distinct('quarry_uid'));
Export.table.toDrive({collection: results, description: DISTRICT + '_volumes', fileFormat: 'CSV',
  selectors: ['quarry_uid','operating_','village','volume_m3','elev_min','ref_mean','flags','volume_low','volume_high',
              'area_m2','pixels_30m','share_filled','share_water']});
Export.table.toDrive({collection: results, description: DISTRICT + '_quarries', fileFormat: 'GeoJSON',
  selectors: ['.geo','quarry_uid','is_duplicate','operating_','village','volume_m3','elev_min','ref_mean']});
print('Ready. Open the Tasks tab and press RUN next to both tasks.');
