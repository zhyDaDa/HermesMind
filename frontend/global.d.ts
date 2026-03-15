declare module '*.css' {
  const content: { [className: string]: string };
  export default content;
}

declare module '@chatui/core/dist/index.css';

interface ImportMetaEnv {
  readonly VITE_VAPID_PUBLIC_KEY?: string;
}

interface ImportMeta {
  readonly env: ImportMetaEnv;
}
