#include "mozilla/embedlite/EmbedInitGlue.h"

int main()
{
    return LoadEmbedLite() ? 0 : 1;
}
