import { HttpException } from '@nestjs/common';
import { type Observable, catchError, throwError } from 'rxjs';

// Un service répond par une erreur { status, message } ; la gateway la rend au client en HTTP.
// Si le service lui-même est injoignable, il n'y a pas de statut : on répond 502 (Bad Gateway).
export function toHttpError<T>() {
  return (source: Observable<T>) =>
    source.pipe(
      catchError((err: unknown) => {
        const e = err as { status?: unknown; message?: string; code?: string };
        const status = typeof e.status === 'number' ? e.status : 502;
        const message = typeof e.status === 'number' ? e.message : `service injoignable (${e.code ?? e.message})`;
        return throwError(() => new HttpException({ statusCode: status, message }, status));
      }),
    );
}
