import { Module } from '@nestjs/common';
import { ClientsModule, Transport } from '@nestjs/microservices';
import { PORTS, RABBITMQ } from '@hopla/contracts';
import { RidesController } from './rides.controller.js';
import { RidesService } from './rides.service.js';

@Module({
  imports: [
    ClientsModule.register([
      {
        name: 'PRICING_CLIENT',
        transport: Transport.TCP,
        options: {
          host: process.env.PRICING_HOST ?? '127.0.0.1',
          port: Number(process.env.PRICING_PORT ?? PORTS.pricing),
        },
      },
      {
        name: 'EVENTS_CLIENT',
        transport: Transport.RMQ,
        options: {
          urls: [process.env.RABBITMQ_URL ?? RABBITMQ.url],
          exchange: RABBITMQ.rideEvents,
          exchangeType: 'fanout',
        },
      },
    ]),
  ],
  controllers: [RidesController],
  providers: [RidesService],
})
export class RidesModule {}
