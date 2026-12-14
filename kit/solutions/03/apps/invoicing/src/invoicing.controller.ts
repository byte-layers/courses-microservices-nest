import { Controller } from '@nestjs/common';
import { EventPattern, Payload } from '@nestjs/microservices';
import { KAFKA, type RideCompleted } from '@hopla/contracts';
import { InvoicingService } from './invoicing.service.js';

@Controller()
export class InvoicingController {
  constructor(private readonly invoicingService: InvoicingService) {}

  @EventPattern(KAFKA.rideEvents)
  async generate(@Payload() event: RideCompleted): Promise<void> {
    await this.invoicingService.generate(event.rideId, event.priceCents);
  }
}
