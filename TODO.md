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
- [ ] Přidat `.gitignore`, odstranit `__pycache__`
- [ ] Přidat `CLAUDE.md` s popisem projektu a pravidly

## Projekty a ovládání
- [ ] Ukládání a otevírání projektů (obrázek, textury, klasifikace, nastavení)
- [ ] Ruční úpravy (spíše přepsání atributu), uložené odděleně od přepočtu

## Klasifikace rastrů
- [ ] Pixely na rozhraní skupin řešit podle prostorového uspořádání (nová metoda Tvary podle pixelů, ověřit na vzorcích)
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

## Skupiny a styly (editace)
- [ ] Sloučení, rozdělení a seskupování skupin pixelů nebo stylů
- [ ] Řazení a přejmenování skupin v tabulce
- [ ] SVG: využít skupiny `<g>`/vrstvy jako styly (podrobnosti později)

## Tvary podle pixelů (další vylepšení)
- [ ] Watershed jako volba „Sledovat hrany“, případně výběr z jistých sousedů
- [ ] Ochrana tenkých linií (1–2 px)
- [ ] Dvě úrovně: skupiny a jednotlivé uzavřené plochy (editace po plochách)

## Náhledy
- [ ] Levý náhled jako živý vektor (SVG) a detail v exportní kvalitě pro viditelný výřez
- [ ] Zmenšování depthmapy podle nejvyšší hodnoty, aby tenké linie nezmizely
- [ ] Export vektorové depthmapy / STL

## Na později (zatím neřešíme)
- [ ] Braillovo písmo
- [ ] Kontrola hmatové čitelnosti
- [ ] Dělení velkého tisku na dlaždice
- [ ] Import z OpenStreetMap
- [ ] Kalibrační tisk, ověření 16 bitů v eufyMake, vzorník textur
- [ ] Export STL, případně Blender pro složité 3D funkce
- [ ] Předělat jednotky při nastavení klasifikace na intuitivnější