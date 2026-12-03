import { Suspense } from 'react';
import { ConectarClient } from './ConectarClient';

// `ConectarClient` lê `?pedido=` (useSearchParams): em export estático exige Suspense.
export default function ConectarPage() {
  return (
    <Suspense fallback={null}>
      <ConectarClient />
    </Suspense>
  );
}
