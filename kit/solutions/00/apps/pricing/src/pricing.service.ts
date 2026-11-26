import { Injectable } from '@nestjs/common';
import { RpcException } from '@nestjs/microservices';
import type { PriceEstimate, ServiceError } from '@hopla/contracts';

// Le tarif Hopla : une prise en charge, un prix au kilomètre, et un minimum par course.
export const BASE_CENTS = 250;
export const PER_KM_CENTS = 120;
export const MINIMUM_CENTS = 700;

@Injectable()
export class PricingService {
  estimate(distanceKm: number): PriceEstimate {
    if (typeof distanceKm !== 'number' || !Number.isFinite(distanceKm) || distanceKm <= 0) {
      const error: ServiceError = { status: 400, message: 'distanceKm doit être un nombre positif' };
      throw new RpcException(error);
    }
    const priceCents = Math.max(BASE_CENTS + Math.round(distanceKm * PER_KM_CENTS), MINIMUM_CENTS);
    return { distanceKm, priceCents, currency: 'EUR' };
  }
}
