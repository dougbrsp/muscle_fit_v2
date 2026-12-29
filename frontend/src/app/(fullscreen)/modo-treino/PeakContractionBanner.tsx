import { IconClockHour4 } from '@tabler/icons-react';
import styles from './workout-mode.module.css';

/** Faixa do pico de contração (#701): vale em CADA repetição. */
export function PeakContractionBanner({ seconds }: { seconds: number | null | undefined }) {
  if (!seconds || seconds <= 0) return null;
  return (
    <div role="note" className={styles.peakBanner}>
      <IconClockHour4 size={18} aria-hidden="true" />
      <span>
        Pico<span className={styles.peakLong}> de contração</span>: segure <span className={styles.peakSeconds}>{seconds} s</span> em cada repetição
      </span>
    </div>
  );
}
