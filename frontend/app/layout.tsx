import '@fontsource/montserrat/700.css';
import '@fontsource/montserrat/600.css';
import '@fontsource/montserrat/500.css';
import '@fontsource/montserrat/400.css';
import type { Metadata } from 'next';
import './globals.css';
export const metadata: Metadata = {title:'OPAQRA / Lens',description:'Protected execution observability'};
export default function Layout({children}:{children:React.ReactNode}) {return <html lang="en"><body>{children}</body></html>}
