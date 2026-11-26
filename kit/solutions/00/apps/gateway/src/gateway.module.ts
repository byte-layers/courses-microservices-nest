import { Module } from '@nestjs/common';
import { ClientsModule, Transport } from '@nestjs/microservices';
import { PORTS } from '@hopla/contracts';
import { HealthController } from './health.controller.js';
import { RIDES_CLIENT } from './rides-client.js';
import { RidesController } from './rides.controller.js';

@Module({
  imports: [
    ClientsModule.register([
      {
        name: RIDES_CLIENT,
        transport: Transport.TCP,
        options: {
          host: process.env.RIDES_HOST ?? '127.0.0.1',
          port: Number(process.env.RIDES_PORT ?? PORTS.rides),
        },
      },
    ]),
  ],
  controllers: [HealthController, RidesController],
})
export class GatewayModule {}
