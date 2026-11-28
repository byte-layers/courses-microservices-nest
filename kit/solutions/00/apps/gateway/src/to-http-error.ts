import { HttpException } from '@nestjs/common';
import { type Observable, catchError, throwError } from 'rxjs';

// Traduit l'erreur d'un service en réponse HTTP : son statut, ou 502 si le service est injoignable.
export function toHttpError<T>() {
  return (source: Observable<T>) =>
    source.pipe(
      catchError((err: { status?: number; message?: string; code?: string }) => {
        const status = typeof err.status === 'number' ? err.status : 502;
        const message = typeof err.status === 'number' ? err.message : `service injoignable (${err.code ?? err.message})`;
        return throwError(() => new HttpException({ statusCode: status, message }, status));
      }),
    );
}
