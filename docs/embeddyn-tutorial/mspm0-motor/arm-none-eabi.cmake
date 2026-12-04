# CMake toolchain file for the GNU Arm Embedded toolchain (arm-none-eabi).
# Put the toolchain on PATH, or set ARM_GCC_PATH to its bin/ folder.
set(CMAKE_SYSTEM_NAME Generic)
set(CMAKE_SYSTEM_PROCESSOR arm)
set(CMAKE_TRY_COMPILE_TARGET_TYPE STATIC_LIBRARY)

if(DEFINED ENV{ARM_GCC_PATH})
  set(_arm_prefix "$ENV{ARM_GCC_PATH}/arm-none-eabi-")
else()
  set(_arm_prefix "arm-none-eabi-")
endif()

set(CMAKE_C_COMPILER   "${_arm_prefix}gcc")
set(CMAKE_ASM_COMPILER "${_arm_prefix}gcc")
set(CMAKE_CXX_COMPILER "${_arm_prefix}g++")
set(CMAKE_OBJCOPY      "${_arm_prefix}objcopy" CACHE FILEPATH "objcopy")
set(CMAKE_SIZE         "${_arm_prefix}size" CACHE FILEPATH "size")

set(CMAKE_FIND_ROOT_PATH_MODE_PROGRAM NEVER)
set(CMAKE_FIND_ROOT_PATH_MODE_LIBRARY ONLY)
set(CMAKE_FIND_ROOT_PATH_MODE_INCLUDE ONLY)
