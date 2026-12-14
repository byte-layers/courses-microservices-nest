import { Controller } from '@nestjs/common';
import { MessagePattern, Payload } from '@nestjs/microservices';
import { RIDES, type Ride, type RideRequest } from '@hopla/contracts';
import { RidesService } from './rides.service.js';

@Controller()
export class RidesController {
  constructor(private readonly ridesService: RidesService) {}

  @MessagePattern(RIDES.request)
  request(@Payload() data: RideRequest): Promise<Ride> {
    return this.ridesService.request(data);
  }

  @MessagePattern(RIDES.findOne)
  findOne(@Payload() id: string): Promise<Ride> {
    return this.ridesService.findOne(id);
  }

  @MessagePattern(RIDES.complete)
  complete(@Payload() id: string): Promise<Ride> {
    return this.ridesService.complete(id);
  }
}
