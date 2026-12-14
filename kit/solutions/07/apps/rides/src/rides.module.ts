import { Module } from '@nestjs/common';
import { ClientsModule, Transport } from '@nestjs/microservices';
import { KAFKA, PORTS } from '@hopla/contracts';
import { RidesController } from './rides.controller.js';
import { RidesRepository } from './rides.repository.js';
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
        transport: Transport.KAFKA,
        options: {
          client: { clientId: 'rides', brokers: [...KAFKA.brokers] },
          producerOnlyMode: true,
        },
      },
    ]),
  ],
  controllers: [RidesController],
  providers: [RidesService, RidesRepository],
})
export class RidesModule {}
