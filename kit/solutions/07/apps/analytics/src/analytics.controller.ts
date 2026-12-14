import { Controller, Logger, type OnModuleDestroy } from '@nestjs/common';
import { Ctx, EventPattern, type KafkaContext, Payload } from '@nestjs/microservices';
import { MongoClient } from 'mongodb';
import { KAFKA, type RideCompleted } from '@hopla/contracts';

// Une course terminée = un document, dont l'identifiant est celui de la course.
interface CompletedRide {
  _id: string;
  riderId: string;
  priceCents: number;
  completedAt: string;
}

@Controller()
export class AnalyticsController implements OnModuleDestroy {
  private readonly logger = new Logger('analytics');
  private readonly client = new MongoClient(process.env.MONGO_URL ?? 'mongodb://127.0.0.1:27017');
  private readonly rides = this.client.db('analytics').collection<CompletedRide>('completed_rides');

  @EventPattern<string>(KAFKA.rideEvents)
  async count(@Payload() event: RideCompleted, @Ctx() context: KafkaContext): Promise<void> {
    // upsert : un événement relu (rejeu du topic) ne compte pas deux fois.
    await this.rides.updateOne(
      { _id: event.rideId },
      { $setOnInsert: { riderId: event.riderId, priceCents: event.priceCents, completedAt: event.completedAt } },
      { upsert: true },
    );
    const [total] = await this.rides
      .aggregate<{ rides: number; revenueCents: number }>([
        { $group: { _id: null, rides: { $sum: 1 }, revenueCents: { $sum: '$priceCents' } } },
      ])
      .toArray();
    const where = `partition ${context.getPartition()}, offset ${context.getMessage().offset}`;
    this.logger.log(`${where} : ${total.rides} course(s), chiffre d'affaires ${total.revenueCents / 100} €`);
  }

  async onModuleDestroy(): Promise<void> {
    await this.client.close();
  }
}
