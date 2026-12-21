# TODO

## Příští úprava
- [ ] Textury roztáhnout na plný rozsah, aby výška textury odpovídala zadaným mm
- [ ] Upozornění před klasifikací a otevřením obrázku, že se ztratí nastavení
- [ ] Přepínač Originál / Skupiny nad levý náhled
- [ ] Přepínač 2D / 3D nad pravý náhled
- [ ] 3D náhled
- [ ] Volitelné automatické generování depthmapy po změně (tlačítko zůstane)
- [ ] „Velikost vzoru“ přejmenovat na „Šířka vzoru“

## Repozitář
- [ ] Přidat `.gitignore`, odstranit `__pycache__`
- [ ] Přidat `CLAUDE.md` s popisem projektu a pravidly

## Projekty a ovládání
- [ ] Ukládání a otevírání projektů (obrázek, textury, klasifikace, nastavení)
- [ ] Ruční úpravy (spíše přepsání atributu), uložené odděleně od přepočtu

## Klasifikace rastrů
- [ ] Pixely na rozhraní skupin řešit podle prostorového uspořádání
- [ ] Čištění drobných plošek
- [ ] Kapátko na vzorové barvy v 2D náhledu
- [ ] Slučování a dělení skupin, oprava štětcem

## Textury
- [ ] Vlastní knihovna textur (SVG, PNG) a import dalších
- [ ] Textury s plynulou změnou výšky (vyzkoušet)

## Vektory a geodata
- [ ] Import vektorů (SVG, PDF)
- [ ] Import SHP, GeoPackage, GeoJSON se správnými souřadnicovými systémy
- [ ] Styly podle barvy, vrstvy nebo atributu
- [ ] Linie a body: šířka, profil, symbol, mezera kolem, vzor ve směru linie
- [ ] Pořadí a skládání vrstev (nahradit, přičíst, vyšší vyhrává)
- [ ] Přemapování skutečných výšek (atributy, DEM) na výšky tisku

## Plugin do QGISu
- [ ] Export balíčku: geometrie, atributy, stálá ID, symbologie, SVG symboly
- [ ] Volitelná výška, textura a její měřítko z atributů
- [ ] Priorita hodnot: ruční přepis, nastavení třídy, QGIS, výchozí
- [ ] Kompozice (název, tiráž, měřítko, směrovka) jako SVG s polohou, texty i jako řetězce
- [ ] Více mapových polí, popisky jako samostatná vrstva
- [ ] Legenda: vyzkoušet sestavení v aplikaci i export z QGISu

## Na později (zatím neřešíme)
- [ ] Braillovo písmo
- [ ] Kontrola hmatové čitelnosti
- [ ] Dělení velkého tisku na dlaždice
- [ ] Import z OpenStreetMap
- [ ] Kalibrační tisk, ověření 16 bitů v eufyMake, vzorník textur
- [ ] Export STL, případně Blender pro složité 3D funkce
