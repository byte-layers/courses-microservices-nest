import { Module } from '@nestjs/common';
import { ClientsModule, Transport } from '@nestjs/microservices';
import { PORTS } from '@hopla/contracts';
import { RidesController } from './rides.controller.js';
import { RidesService } from './rides.service.js';

@Module({
  imports: [
    // TODO (étape 00) : déclarer le client PRICING_CLIENT vers pricing
  ],
  controllers: [RidesController],
  providers: [RidesService],
})
export class RidesModule {}
