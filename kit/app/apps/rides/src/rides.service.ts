import { randomUUID } from 'node:crypto';
import { Inject, Injectable } from '@nestjs/common';
import { type ClientProxy, RpcException } from '@nestjs/microservices';
import { catchError, lastValueFrom, throwError, timeout } from 'rxjs';
import {
  PRICING,
  type EstimateRequest,
  type PriceEstimate,
  type Ride,
  type RideRequest,
  type ServiceError,
} from '@hopla/contracts';
import { PRICING_CLIENT } from './pricing-client.js';

@Injectable()
export class RidesService {
  // Les courses vivent en mémoire : elles disparaissent quand le service redémarre.
  private readonly rides = new Map<string, Ride>();

  // TODO (étape 0) : injecter le client vers pricing.
  //  constructor(@Inject(PRICING_CLIENT) private readonly pricing: ClientProxy) {}

  async request(data: RideRequest): Promise<Ride> {
    // TODO (étape 0) : demander le prix à pricing avant de créer la course.
    //  - this.pricing.send<PriceEstimate, EstimateRequest>(PRICING.estimate, { distanceKm: ... }) ;
    //  - .pipe(timeout(2000), catchError(...)) : voir le texte de l'étape ;
    //  - lastValueFrom(...) transforme la réponse en promesse, à attendre avec await.
    const ride: Ride = {
      ...data,
      id: randomUUID(),
      status: 'requested',
      priceCents: 0, // TODO (étape 0) : le prix renvoyé par pricing
      requestedAt: new Date().toISOString(),
    };
    this.rides.set(ride.id, ride);
    return ride;
  }

  findOne(id: string): Ride {
    const ride = this.rides.get(id);
    if (!ride) {
      const error: ServiceError = { status: 404, message: `Course ${id} inconnue` };
      throw new RpcException(error);
    }
    return ride;
  }
}

// Traduit l'échec de l'appel à pricing en une erreur que la gateway saura lire.
export function pricingFailure(err: unknown): ServiceError {
  const e = err as { name?: string; code?: string; status?: number; message?: string };
  if (typeof e.status === 'number') return { status: e.status, message: e.message ?? 'Erreur de pricing' };
  if (e.name === 'TimeoutError') return { status: 504, message: 'pricing ne répond pas à temps' };
  return { status: 503, message: `pricing est injoignable (${e.code ?? e.message ?? 'erreur inconnue'})` };
}
