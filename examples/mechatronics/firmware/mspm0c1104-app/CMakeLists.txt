# Bare-metal MSPM0 DriverLib project for lp_mspm0c1104 (MSPM0C1104), from the Pin Configurator's project export.
# Build: ./build.sh (Debug, -Og) or ./build.sh release (-Os).
cmake_minimum_required(VERSION 3.20)
if(NOT CMAKE_TOOLCHAIN_FILE)
  set(CMAKE_TOOLCHAIN_FILE "${CMAKE_CURRENT_SOURCE_DIR}/arm-none-eabi.cmake")
endif()
project(lp_mspm0c1104 C ASM)
set(CMAKE_C_STANDARD 11)

# MSPM0 SDK: -DMSPM0_SDK_PATH=... or the MSPM0_SDK_PATH environment variable.
set(MSPM0_SDK_PATH "$ENV{MSPM0_SDK_PATH}" CACHE PATH "TI MSPM0 SDK")
set(SDK "${MSPM0_SDK_PATH}/source")
if(NOT EXISTS "${SDK}/ti/driverlib/driverlib.h")
  message(FATAL_ERROR "Set MSPM0_SDK_PATH to a TI MSPM0 SDK (https://www.ti.com/tool/MSPM0-SDK)")
endif()

add_executable(${PROJECT_NAME}
  main.c
  pin_config.c
  ti_msp_dl_config.c
  "${SDK}/ti/devices/msp/m0p/startup_system_files/gcc/startup_mspm0c110x_gcc.c")
set_target_properties(${PROJECT_NAME} PROPERTIES SUFFIX ".elf")

set(CPU_FLAGS -mcpu=cortex-m0plus -mthumb -mfloat-abi=soft)
target_compile_definitions(${PROJECT_NAME} PRIVATE __MSPM0C1104__)
target_include_directories(${PROJECT_NAME} PRIVATE
  "${CMAKE_CURRENT_SOURCE_DIR}"
  "${SDK}"
  "${SDK}/third_party/CMSIS/Core/Include")
# Debug (default): -Og keeps variables and steps readable in the debugger; Release: -Os.
if(NOT CMAKE_BUILD_TYPE)
  set(CMAKE_BUILD_TYPE Debug CACHE STRING "Debug or Release" FORCE)
endif()
target_compile_options(${PROJECT_NAME} PRIVATE ${CPU_FLAGS} $<IF:$<CONFIG:Release>,-Os,-Og> -g3
  -ffunction-sections -fdata-sections -Wall -Wextra)
target_link_options(${PROJECT_NAME} PRIVATE ${CPU_FLAGS}
  -nostartfiles
  -T${SDK}/ti/devices/msp/m0p/linker_files/gcc/mspm0c1104.lds
  --specs=nano.specs --specs=nosys.specs
  -Wl,--gc-sections -Wl,-Map=${PROJECT_NAME}.map)
target_link_libraries(${PROJECT_NAME} PRIVATE "${SDK}/ti/driverlib/lib/gcc/m0p/mspm0c110x/driverlib.a")

add_custom_command(TARGET ${PROJECT_NAME} POST_BUILD
  COMMAND ${CMAKE_OBJCOPY} -O ihex $<TARGET_FILE:${PROJECT_NAME}> ${PROJECT_NAME}.hex
  COMMAND ${CMAKE_OBJCOPY} -O binary $<TARGET_FILE:${PROJECT_NAME}> ${PROJECT_NAME}.bin
  COMMAND ${CMAKE_SIZE} $<TARGET_FILE:${PROJECT_NAME}>
  VERBATIM)
