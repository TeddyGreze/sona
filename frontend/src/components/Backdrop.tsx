import { AnimatePresence, motion } from 'motion/react'

/** La pochette, floutée et saturée, baigne l'arrière-plan (comme l'écran « À l'écoute » d'Apple Music). */
export function Backdrop({ src }: { src: string | null }) {
  return (
    <div className="backdrop" aria-hidden>
      <AnimatePresence>
        {src ? (
          <motion.img
            key={src}
            src={src}
            alt=""
            initial={{ opacity: 0, scale: 1.15 }}
            animate={{ opacity: 1, scale: 1.3 }}
            exit={{ opacity: 0 }}
            transition={{ opacity: { duration: 0.9 }, scale: { duration: 1.6, ease: [0.32, 0.72, 0, 1] } }}
          />
        ) : null}
      </AnimatePresence>
    </div>
  )
}
