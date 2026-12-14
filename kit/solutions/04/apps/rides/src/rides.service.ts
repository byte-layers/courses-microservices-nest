import { randomUUID } from 'node:crypto';
import { Inject, Injectable } from '@nestjs/common';
import { type ClientProxy, RpcException } from '@nestjs/microservices';
import { catchError, lastValueFrom, throwError, timeout } from 'rxjs';
import { PricingClient } from './pricing.client.js';
import { KAFKA, PRICING, type EstimateRequest, type RideCompleted, type PriceEstimate, type Ride, type RideRequest } from '@hopla/contracts';

@Injectable()
export class RidesService {
  private readonly rides = new Map<string, Ride>();

  constructor(
    private readonly pricing: PricingClient,
    @Inject('EVENTS_CLIENT') private readonly events: ClientProxy,
  ) {}

  async request(data: RideRequest): Promise<Ride> {
    const pricing = await this.pricing.pick();
    const estimate = await lastValueFrom(
      pricing.send<PriceEstimate, EstimateRequest>(PRICING.estimate, { distanceKm: data.distanceKm }).pipe(
        timeout(2000),
        catchError((err: unknown) => throwError(() => new RpcException(pricingFailure(err)))),
      ),
    );
    const ride: Ride = {
      ...data,
      id: randomUUID(),
      status: 'requested',
      priceCents: estimate.priceCents,
      requestedAt: new Date().toISOString(),
    };
    this.rides.set(ride.id, ride);
    return ride;
  }

  findOne(id: string): Ride {
    const ride = this.rides.get(id);
    if (!ride) throw new RpcException({ status: 404, message: `Course ${id} inconnue` });
    return ride;
  }

  complete(id: string): Ride {
    const ride = this.findOne(id);
    ride.status = 'completed';
    const event: RideCompleted = {
      rideId: ride.id,
      riderId: ride.riderId,
      priceCents: ride.priceCents,
      completedAt: new Date().toISOString(),
    };
    this.events.emit(KAFKA.rideEvents, { key: ride.id, value: event });
    return ride;
  }
}

// Traduit l'échec d'un appel à pricing en { status, message }.
function pricingFailure(err: unknown) {
  const e = err as { name?: string; code?: string; status?: number; message?: string };
  if (typeof e.status === 'number') return { status: e.status, message: e.message };
  if (e.name === 'TimeoutError') return { status: 504, message: 'pricing ne répond pas à temps' };
  return { status: 503, message: `pricing est injoignable (${e.code ?? e.message})` };
}
