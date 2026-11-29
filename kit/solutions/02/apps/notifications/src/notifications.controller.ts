import { Controller, Logger } from '@nestjs/common';
import { EventPattern, Payload } from '@nestjs/microservices';
import { KAFKA, type RideCompleted } from '@hopla/contracts';

@Controller()
export class NotificationsController {
  private readonly logger = new Logger('notifications');

  @EventPattern(KAFKA.rideEvents)
  notify(@Payload() event: RideCompleted): void {
    this.logger.log(`SMS à ${event.riderId} : merci d'avoir voyagé avec Hopla, ${event.priceCents / 100} €`);
  }
}
