import { Injectable } from '@nestjs/common';
import { RpcException } from '@nestjs/microservices';
import type { PriceEstimate } from '@hopla/contracts';

@Injectable()
export class PricingService {
  estimate(distanceKm: number): PriceEstimate {
    if (!Number.isFinite(distanceKm) || distanceKm <= 0) {
      throw new RpcException({ status: 400, message: 'distanceKm doit être un nombre positif' });
    }
    const priceCents = Math.max(250 + Math.round(distanceKm * 120), 700);
    return { distanceKm, priceCents, currency: 'EUR' };
  }
}
