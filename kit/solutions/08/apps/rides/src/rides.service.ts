import { randomUUID } from 'node:crypto';
import { Inject, Injectable } from '@nestjs/common';
import { type ClientProxy, RpcException } from '@nestjs/microservices';
import { catchError, lastValueFrom, throwError, timeout } from 'rxjs';
import { PricingClient } from './pricing.client.js';
import { KAFKA, PRICING, type EstimateRequest, type RideCompleted, type PriceEstimate, type Ride, type RideRequest } from '@hopla/contracts';
import { RidesRepository } from './rides.repository.js';

@Injectable()
export class RidesService {
  constructor(
    private readonly repository: RidesRepository,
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
    await this.repository.insert(ride);
    return ride;
  }

  async findOne(id: string): Promise<Ride> {
    const ride = await this.repository.findById(id);
    if (!ride) throw new RpcException({ status: 404, message: `Course ${id} inconnue` });
    return ride;
  }

  async complete(id: string): Promise<Ride> {
    const ride = await this.repository.markCompleted(id);
    if (!ride) throw new RpcException({ status: 404, message: `Course ${id} inconnue` });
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
