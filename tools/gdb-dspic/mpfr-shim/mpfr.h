/* Minimal MPFR 4.2 declarations for building GDB against the installed
   libmpfr.so.6 (no libmpfr-dev on this host).  Only the API GDB and the
   toplevel configure check use; types follow MPFR 4.x on LP64.  */
#ifndef __MPFR_H
#define __MPFR_H
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#include <gmp.h>
#ifdef __cplusplus
extern "C" {
#endif
#define MPFR_VERSION_MAJOR 4
#define MPFR_VERSION_MINOR 2
#define MPFR_VERSION_PATCHLEVEL 1
#define MPFR_VERSION_STRING "4.2.1"
#define MPFR_VERSION_NUM(a,b,c) (((a) << 16L) | ((b) << 8) | (c))
#define MPFR_VERSION MPFR_VERSION_NUM(4,2,1)
typedef long mpfr_prec_t;
typedef int mpfr_sign_t;
typedef long mpfr_exp_t;
typedef unsigned long mpfr_uexp_t;
typedef struct {
  mpfr_prec_t _mpfr_prec;
  mpfr_sign_t _mpfr_sign;
  mpfr_exp_t _mpfr_exp;
  mp_limb_t *_mpfr_d;
} __mpfr_struct;
typedef __mpfr_struct mpfr_t[1];
typedef __mpfr_struct *mpfr_ptr;
typedef const __mpfr_struct *mpfr_srcptr;
typedef enum {
  MPFR_RNDN = 0, MPFR_RNDZ, MPFR_RNDU, MPFR_RNDD, MPFR_RNDA, MPFR_RNDF,
  MPFR_RNDNA = -1
} mpfr_rnd_t;
const char *mpfr_get_version (void);
void mpfr_init (mpfr_ptr);
void mpfr_init2 (mpfr_ptr, mpfr_prec_t);
void mpfr_clear (mpfr_ptr);
mpfr_prec_t mpfr_get_prec (mpfr_srcptr);
int mpfr_set (mpfr_ptr, mpfr_srcptr, mpfr_rnd_t);
int mpfr_set_ui (mpfr_ptr, unsigned long, mpfr_rnd_t);
int mpfr_set_d (mpfr_ptr, double, mpfr_rnd_t);
int mpfr_set_ui_2exp (mpfr_ptr, unsigned long, mpfr_exp_t, mpfr_rnd_t);
void mpfr_set_nan (mpfr_ptr);
void mpfr_set_inf (mpfr_ptr, int);
void mpfr_set_zero (mpfr_ptr, int);
int __gmpfr_set_sj (mpfr_ptr, intmax_t, mpfr_rnd_t);
int __gmpfr_set_uj (mpfr_ptr, uintmax_t, mpfr_rnd_t);
intmax_t __gmpfr_mpfr_get_sj (mpfr_srcptr, mpfr_rnd_t);
#define mpfr_set_sj __gmpfr_set_sj
#define mpfr_set_uj __gmpfr_set_uj
#define mpfr_get_sj __gmpfr_mpfr_get_sj
double mpfr_get_d (mpfr_srcptr, mpfr_rnd_t);
unsigned long mpfr_get_ui (mpfr_srcptr, mpfr_rnd_t);
int mpfr_frexp (mpfr_exp_t *, mpfr_ptr, mpfr_srcptr, mpfr_rnd_t);
int mpfr_strtofr (mpfr_ptr, const char *, char **, int, mpfr_rnd_t);
int mpfr_sprintf (char *, const char *, ...);
int mpfr_snprintf (char *, size_t, const char *, ...);
int mpfr_add (mpfr_ptr, mpfr_srcptr, mpfr_srcptr, mpfr_rnd_t);
int mpfr_sub (mpfr_ptr, mpfr_srcptr, mpfr_srcptr, mpfr_rnd_t);
int mpfr_mul (mpfr_ptr, mpfr_srcptr, mpfr_srcptr, mpfr_rnd_t);
int mpfr_div (mpfr_ptr, mpfr_srcptr, mpfr_srcptr, mpfr_rnd_t);
int mpfr_pow (mpfr_ptr, mpfr_srcptr, mpfr_srcptr, mpfr_rnd_t);
int mpfr_min (mpfr_ptr, mpfr_srcptr, mpfr_srcptr, mpfr_rnd_t);
int mpfr_max (mpfr_ptr, mpfr_srcptr, mpfr_srcptr, mpfr_rnd_t);
int mpfr_atan2 (mpfr_ptr, mpfr_srcptr, mpfr_srcptr, mpfr_rnd_t);
int mpfr_sub_ui (mpfr_ptr, mpfr_srcptr, unsigned long, mpfr_rnd_t);
int mpfr_mul_2ui (mpfr_ptr, mpfr_srcptr, unsigned long, mpfr_rnd_t);
int mpfr_mul_2si (mpfr_ptr, mpfr_srcptr, long, mpfr_rnd_t);
int mpfr_neg (mpfr_ptr, mpfr_srcptr, mpfr_rnd_t);
int mpfr_erfc (mpfr_ptr, mpfr_srcptr, mpfr_rnd_t);
int mpfr_subnormalize (mpfr_ptr, int, mpfr_rnd_t);
int mpfr_cmp (mpfr_srcptr, mpfr_srcptr);
int mpfr_sgn (mpfr_srcptr);
int mpfr_less_p (mpfr_srcptr, mpfr_srcptr);
int mpfr_equal_p (mpfr_srcptr, mpfr_srcptr);
int mpfr_zero_p (mpfr_srcptr);
int mpfr_nan_p (mpfr_srcptr);
int mpfr_inf_p (mpfr_srcptr);
#ifdef __cplusplus
}
#endif
#endif
