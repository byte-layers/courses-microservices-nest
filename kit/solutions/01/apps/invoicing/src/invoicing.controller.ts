import { Controller } from '@nestjs/common';
import { Ctx, EventPattern, Payload, type RmqContext } from '@nestjs/microservices';
import { EVENTS, type RideCompleted } from '@hopla/contracts';
import { InvoicingService } from './invoicing.service.js';

@Controller()
export class InvoicingController {
  constructor(private readonly invoicingService: InvoicingService) {}

  @EventPattern<string>(EVENTS.rideCompleted)
  async generate(@Payload() event: RideCompleted, @Ctx() context: RmqContext): Promise<void> {
    await this.invoicingService.generate(event.rideId, event.priceCents, context.getMessage().fields.redelivered);
    context.getChannelRef().ack(context.getMessage());
  }
}
