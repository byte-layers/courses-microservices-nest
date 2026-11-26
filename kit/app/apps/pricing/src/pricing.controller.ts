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

  // TODO (étape 0) : répondre au message PRICING.estimate.
  //  - décorer la méthode avec @MessagePattern(...) et le nom du message ;
  //  - recevoir les données avec @Payload(), de type EstimateRequest ;
  //  - si DELAY_MS > 0, attendre avec `await sleep(DELAY_MS)` ;
  //  - renvoyer this.pricing.estimate(...) avec la distance reçue.
}
