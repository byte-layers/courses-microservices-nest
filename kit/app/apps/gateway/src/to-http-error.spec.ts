import { HttpException } from '@nestjs/common';
import { firstValueFrom, throwError } from 'rxjs';
import { toHttpError } from './to-http-error.js';

describe('toHttpError', () => {
  it("garde le statut d'une erreur renvoyée par un service", async () => {
    const failing = throwError(() => ({ status: 404, message: 'Course x inconnue' })).pipe(toHttpError());
    await expect(firstValueFrom(failing)).rejects.toMatchObject({ status: 404 });
  });

  it('répond 502 quand le service est injoignable', async () => {
    const failing = throwError(() => Object.assign(new Error('connect'), { code: 'ECONNREFUSED' })).pipe(toHttpError());
    const err = await firstValueFrom(failing).catch((e: unknown) => e);
    expect(err).toBeInstanceOf(HttpException);
    expect((err as HttpException).getStatus()).toBe(502);
  });
});
