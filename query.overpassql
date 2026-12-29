[out:json][timeout:120];
area["ISO3166-1"="PL"][admin_level=2]->.pl;
rel(area.pl)[type=enforcement][enforcement=average_speed]->.r;
.r out body geom;
way(r.r:"section");
out tags;
