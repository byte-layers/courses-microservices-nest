import { Controller } from '@nestjs/common';
import { Ctx, EventPattern, Payload, type RmqContext } from '@nestjs/microservices';
import { INVOICING, type GenerateInvoice } from '@hopla/contracts';
import { InvoicingService } from './invoicing.service.js';

@Controller()
export class InvoicingController {
  constructor(private readonly invoicingService: InvoicingService) {}

  @EventPattern<string>(INVOICING.generate)
  async generate(@Payload() command: GenerateInvoice, @Ctx() context: RmqContext): Promise<void> {
    await this.invoicingService.generate(command.rideId, command.priceCents, context.getMessage().fields.redelivered);
    context.getChannelRef().ack(context.getMessage());
  }
}
