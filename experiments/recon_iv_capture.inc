        auto interval = [](id<MTLCommandBuffer> cb) {
            if (!cb) return 0.0;
            [cb waitUntilCompleted];
            if (cb.status != MTLCommandBufferStatusCompleted || cb.error)
                metalError("Upstream dispatch failed", cb.error);
            double seconds = cb.GPUEndTime - cb.GPUStartTime;
            require(std::isfinite(seconds) && seconds > 0, "Invalid dispatch interval");
            return seconds;
        };
        const double traceTime = interval(tracing);
        const double reduction = interval(reducing);
        const double resolution = interval(resolving);
        const double displayTime = interval(command);
        const double between = command.GPUStartTime - tracing.GPUEndTime;
        require(between > reduction + resolution, "Invalid reconstruction span");
        if (variant)
            require(reducing.GPUStartTime >= tracing.GPUEndTime &&
                    resolving.GPUStartTime >= reducing.GPUEndTime &&
                    command.GPUStartTime >= resolving.GPUEndTime, "Unordered stages");
        if (capturePath) {
            auto dump = [&](const char* prefix, id<MTLBuffer> buf) {
                auto count = buf.length / sizeof(float);
                const float* ptr = static_cast<const float*>(buf.contents);
                for (size_t j = 0; j < count; ++j)
                    require(std::isfinite(ptr[j]), "Nonfinite reconstruction sample");
                const auto path = std::string(capturePath) + "/" + prefix +
                                  "-" + std::to_string(i + 1) + ".f32";
                auto file = std::fopen(path.c_str(), "wbx");
                require(file != nullptr, "Cannot create new capture");
                const bool wrote = std::fwrite(ptr, sizeof(float), count, file) == count;
                require(std::fclose(file) == 0 && wrote, "Incomplete reconstruction probe");
            };
            dump("film", film);
            dump("resolved", filtered);
            if (variant) {
                dump("small", smallFilm);
                dump("low", lowFiltered);
            }
        }
        report(device.name, i + 1, elapsed(frameStart), gpu, pose, setup,
               traceTime, between, displayTime, reduction, resolution, quality, variant);
