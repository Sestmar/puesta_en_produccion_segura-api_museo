import { ShareNetwork } from "@phosphor-icons/react";

import { WEB_URL } from "@/lib/env";
import { isNative } from "@/lib/platform";

interface ShareButtonProps {
  title: string;
  /** Ruta interna de la SPA, p. ej. `/obras/12`. */
  path: string;
}

/**
 * Abre la hoja de compartir del sistema. Solo se muestra en la app nativa:
 * la web no cambia.
 */
export function ShareButton({ title, path }: ShareButtonProps) {
  if (!isNative()) return null;

  async function onClick() {
    const { Share } = await import("@capacitor/share");
    await Share.share({
      title,
      text: `${title} · Museo`,
      url: WEB_URL ? `${WEB_URL}${path}` : undefined,
      dialogTitle: "Compartir obra",
    }).catch(() => {
      // El usuario cerró la hoja de compartir: no es un error.
    });
  }

  return (
    <button
      type="button"
      onClick={() => void onClick()}
      className="inline-flex h-11 w-fit items-center gap-2 rounded-pill border border-ink-600 px-5 font-display text-[11px] font-bold uppercase tracking-[0.14em] text-bone-100 transition-colors hover:border-gold-500 hover:text-gold-400"
    >
      <ShareNetwork size={16} weight="bold" /> Compartir
    </button>
  );
}
