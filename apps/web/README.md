# apps/web — MOVA

Уеб интерфейсът: React + TypeScript + Vite, карта с [MapLibre GL JS](https://maplibre.org/).

Засега показва картата на Меден рудник и предварителния изследван район. Резултати от симулации още няма.

## Стартиране

Нужен е Node.js 24 LTS. От папката `apps/web`:

```powershell
npm install
npm run dev      # http://localhost:5173
npm run build    # проверка на типовете + сглобяване в dist/
npm run lint
```

## Карта

Подложката е от [OpenFreeMap](https://openfreemap.org/) (безплатна, без ключ). Данни © участниците в [OpenStreetMap](https://www.openstreetmap.org/copyright). Атрибуцията се показва долу вдясно на картата.
