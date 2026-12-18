from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import exception_handler


def erp_exception_handler(exc, context):
    response = exception_handler(exc, context)
    if response is not None:
        detail = response.data
        message = 'An error occurred'
        if isinstance(detail, dict):
            if 'detail' in detail:
                message = str(detail['detail'])
            elif 'message' in detail:
                message = str(detail['message'])
            else:
                first_key = next(iter(detail))
                first_val = detail[first_key]
                if isinstance(first_val, list) and first_val:
                    message = f'{first_key}: {first_val[0]}'
                else:
                    message = f'{first_key}: {first_val}'
        elif isinstance(detail, list) and detail:
            message = str(detail[0])

        return Response(
            {
                'success': False,
                'message': message,
                'errors': detail,
            },
            status=response.status_code,
        )

    return Response(
        {
            'success': False,
            'message': str(exc) or 'Internal server error',
        },
        status=status.HTTP_500_INTERNAL_SERVER_ERROR,
    )
