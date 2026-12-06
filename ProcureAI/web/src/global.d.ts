// Lets TypeScript accept plain CSS imports (e.g. `import "./globals.css"` in app/layout.tsx).
// Next.js bundles the CSS itself; newer TypeScript versions (as bundled with recent VS Code)
// otherwise flag side-effect imports that have no type declaration (ts2882).
declare module "*.css";
