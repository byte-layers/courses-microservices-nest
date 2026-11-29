import { Controller, Logger } from '@nestjs/common';
import { Ctx, EventPattern, type KafkaContext, Payload } from '@nestjs/microservices';
import { KAFKA, type RideCompleted } from '@hopla/contracts';

@Controller()
export class AnalyticsController {
  private readonly logger = new Logger('analytics');
  private rides = 0;
  private revenueCents = 0;

  @EventPattern<string>(KAFKA.rideEvents)
  count(@Payload() event: RideCompleted, @Ctx() context: KafkaContext): void {
    this.rides += 1;
    this.revenueCents += event.priceCents;
    const where = `partition ${context.getPartition()}, offset ${context.getMessage().offset}`;
    this.logger.log(`${where} : ${this.rides} course(s), chiffre d'affaires ${this.revenueCents / 100} €`);
  }
}
