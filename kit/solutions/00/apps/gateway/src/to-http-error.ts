import { HttpException } from '@nestjs/common';
import { type Observable, catchError, throwError } from 'rxjs';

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
