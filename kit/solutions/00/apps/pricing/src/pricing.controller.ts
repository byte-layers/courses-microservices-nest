import { setTimeout as sleep } from 'node:timers/promises';
import { Controller } from '@nestjs/common';
import { MessagePattern, Payload } from '@nestjs/microservices';
import { PRICING, type EstimateRequest, type PriceEstimate } from '@hopla/contracts';
import { PricingService } from './pricing.service.js';

// Un retard artificiel, réglable au lancement (PRICING_DELAY_MS=3000), pour simuler un service lent.
const DELAY_MS = Number(process.env.PRICING_DELAY_MS ?? 0);

@Controller()
export class PricingController {
  constructor(private readonly pricing: PricingService) {}

  @MessagePattern(PRICING.estimate)
  async estimate(@Payload() data: EstimateRequest): Promise<PriceEstimate> {
    if (DELAY_MS > 0) await sleep(DELAY_MS);
    return this.pricing.estimate(data.distanceKm);
  }
}
