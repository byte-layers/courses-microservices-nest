import { Controller, Logger } from '@nestjs/common';
import { Ctx, EventPattern, Payload, type RmqContext } from '@nestjs/microservices';
import { EVENTS, type RideCompleted } from '@hopla/contracts';

@Controller()
export class NotificationsController {
  private readonly logger = new Logger('notifications');

  @EventPattern<string>(EVENTS.rideCompleted)
  notify(@Payload() event: RideCompleted, @Ctx() context: RmqContext): void {
    this.logger.log(`SMS à ${event.riderId} : merci d'avoir voyagé avec Hopla, ${event.priceCents / 100} €`);
    context.getChannelRef().ack(context.getMessage());
  }
}
