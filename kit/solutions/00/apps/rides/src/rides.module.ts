import { Module } from '@nestjs/common';
import { ClientsModule, Transport } from '@nestjs/microservices';
import { PORTS } from '@hopla/contracts';
import { PRICING_CLIENT } from './pricing-client.js';
import { RidesController } from './rides.controller.js';
import { RidesService } from './rides.service.js';

@Module({
  imports: [
    // Un client TCP vers pricing, injectable sous le nom PRICING_CLIENT.
    ClientsModule.register([
      {
        name: PRICING_CLIENT,
        transport: Transport.TCP,
        options: {
          host: process.env.PRICING_HOST ?? '127.0.0.1',
          port: Number(process.env.PRICING_PORT ?? PORTS.pricing),
        },
      },
    ]),
  ],
  controllers: [RidesController],
  providers: [RidesService],
})
export class RidesModule {}
