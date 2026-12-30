# TODO

## Příští úprava
- [x] Textury roztáhnout na plný rozsah, aby výška textury odpovídala zadaným mm
- [x] Upozornění před klasifikací a otevřením obrázku, že se ztratí nastavení
- [x] Přepínač Originál / Skupiny nad levý náhled
- [x] Přepínač 2D / 3D nad pravý náhled
- [x] 3D náhled
- [x] Volitelné automatické generování depthmapy po změně (tlačítko zůstane)
- [x] „Velikost vzoru“ přejmenovat na „Šířka vzoru“

## Repozitář
- [x] Přidat `.gitignore`, odstranit `__pycache__`

## Projekty a ovládání
- [ ] Ukládání a načítání projektu
- [ ] Manuální editace skupin
- [ ] Popupy při delších operacích
- [ ] Optimalizace použití paměti
- [ ] Zprovoznění images v svg včetně klasifikace
- [ ] Práce s několika vrstvami, stromová struktura skupin => navazuje na images v klasifikaci
- [ ] Redesign UI na základě nových funkcí => navazuje na více vrstev
- [ ] Přidání filtrů na depthmapu (mean, median, modal,... zachování hran přes rotační nebo kombinaci)

## Klasifikace
- [x] Pixely na rozhraní skupin řešit podle prostorového uspořádání (nová metoda Tvary podle pixelů, ověřit na vzorcích)
- [x] Čištění drobných plošek
- [ ] Kapátko na vzorové barvy v 2D náhledu
- [ ] Operace se skupinami

## Textury
- [ ] Vlastní knihovna textur (SVG, PNG) a import dalších
- [x] Textury s plynulou změnou výšky (vyzkoušet)
- [ ] Procedurální textury => patterny jako v qgisu

## Vektory
- [x] Import SVG (první verze)
- [ ] Import PDF (optional)
- [ ] Jednotky a dpi u SVG bez pevné velikosti (px při 300 dpi z Affinity)
- [ ] Advanced stylování z SVG
- [x] Styly podle barvy, vrstvy nebo atributu
- [ ] Linie a body: šířka, profil, symbol, mezera kolem, vzor ve směru linie

## Geodata
- [ ] Import SHP, GeoPackage, GeoJSON se správnými souřadnicovými systémy


## Plugin do QGISu
- [ ] Export balíčku: geometrie, atributy, stálá ID, symbologie, SVG symboly
- [ ] Volitelná výška, textura a její měřítko z atributů
- [ ] Priorita hodnot: ruční přepis, nastavení třídy, QGIS, výchozí
- [ ] Kompozice (název, tiráž, měřítko, směrovka) jako SVG s polohou, texty i jako řetězce
- [ ] Více mapových polí, popisky jako samostatná vrstva
- [ ] Legenda: vyzkoušet sestavení v aplikaci i export z QGISu

## Skupiny a styly (editace)
- [ ] Sloučení, rozdělení a seskupování skupin pixelů nebo stylů
- [ ] Řazení a přejmenování skupin v tabulce
- [x] SVG: skupiny `<g>` a vrstvy jako strom stylů s děděním po vlastnostech
- [ ] Výplň a obrys jako dvě sady nastavení na jednom řádku, obrys bez textury (ověřit)
- [x] Pojmenované styly s živým propojením a správce stylů (úplné sady hodnot, bez ukládání)
- [ ] Částečné styly (jen některé vlastnosti), odpojení stylu a „Uložit jako styl“
- [x] Původ hodnoty v tabulce (vlastní normálně, ze stylu modře, zděděná šedě)
- [ ] Ukládání knihovny stylů (JSON v uživatelské složce, přenosné cesty textur)
- [x] Operace Základ / Přičíst / Odečíst / Ignorovat jako součást stylu; základ podle viditelného prvku nebo nejvyšší výšky (globální režim), omezení zdola na 0
- [ ] Operace: uvnitř jedné vrstvy (skupina na nejvyšší úrovni SVG) platí pro pixel jen horní prvek; úsporné uložení vrstev v paměti
- [ ] Operace při exportu z vektoru po pruzích: každá vrstva se vykresluje zvlášť (pomalejší)
- [ ] Ruční seskupení prvků a přejmenování, viditelnost (oko jako v Affinity)
- [ ] Změna pořadí a přesun prvků do jiné skupiny (přetahování, strom se překreslí z modelu), nová skupina
- [ ] Vrácení vlastní hodnoty na zděděnou (jiný způsob ovládání než kontextové menu)

## Tvary podle pixelů (další vylepšení)
- [ ] Watershed jako volba „Sledovat hrany“, případně výběr z jistých sousedů
- [ ] Ochrana tenkých linií (1–2 px)
- [ ] Dvě úrovně: skupiny a jednotlivé uzavřené plochy (editace po plochách)

## Náhledy
- [ ] Levý náhled jako živý vektor (SVG) a detail v exportní kvalitě pro viditelný výřez
- [ ] Zmenšování depthmapy podle nejvyšší hodnoty, aby tenké linie nezmizely
- [ ] Přepínač vektorový / pixelový náhled podle zvoleného rozlišení, rastrová mřížka při velkém přiblížení
- [ ] Úsporné uložení skupin (1 bajt na pixel pro do 255 skupin, 2 bajty pro více) místo 4 bajtů
- [ ] Detail viditelné oblasti: ukládání výsledků do paměti, přesnější maximum výšky pro normalizaci
- [ ] Export vektorové depthmapy / STL

## Na později (zatím neřešíme)
- [ ] Braillovo písmo
- [ ] Kontrola hmatové čitelnosti
- [ ] Dělení velkého tisku na dlaždice
- [ ] Import z OpenStreetMap
- [ ] Kalibrační tisk, ověření 16 bitů v eufyMake, vzorník textur
- [ ] Export STL, případně Blender pro složité 3D funkce
- [ ] Předělat jednotky při nastavení klasifikace na intuitivnější